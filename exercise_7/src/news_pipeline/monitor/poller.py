"""Polling orchestrator for the Monitor.

Polls all configured feeds, deduplicates against the persistent seen-store,
publishes new items to RabbitMQ, and marks them seen only after RabbitMQ
confirmed the publication.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import List

import httpx
from faststream.rabbit import RabbitBroker

from news_pipeline.monitor import metrics
from news_pipeline.monitor.dedup import SeenStore
from news_pipeline.monitor.feeds import fetch_feed, iter_feed_urls, parse_feed
from news_pipeline.monitor.publisher import declare_news_queue, publish_items
from news_pipeline.schemas import NewsItem

logger = logging.getLogger(__name__)


async def _load_feed(client: httpx.AsyncClient, url: str, source: str) -> List[NewsItem]:
    started = time.perf_counter()
    try:
        content = await fetch_feed(client, url)
    except Exception as exc:
        metrics.FEED_FETCH.labels(source=source, outcome="fetch_error").inc()
        logger.error("Feed source=%s url=%s failed: %s", source, url, exc)
        return []
    finally:
        metrics.FEED_FETCH_DURATION.labels(source=source).observe(time.perf_counter() - started)

    try:
        items = parse_feed(content, url, source)
    except Exception as exc:
        metrics.FEED_FETCH.labels(source=source, outcome="parse_error").inc()
        logger.error("Feed source=%s url=%s failed to parse: %s", source, url, exc)
        return []

    metrics.FEED_FETCH.labels(source=source, outcome="ok").inc()
    metrics.LAST_FEED_SUCCESS.labels(source=source).set(time.time())
    return items


async def poll_all_feeds(
    broker: RabbitBroker,
    seen_store: SeenStore,
    client: httpx.AsyncClient,
) -> int:
    """Poll every configured feed once and publish new items.

    Returns the number of messages confirmed by RabbitMQ in this invocation.
    Feed failures are isolated so one bad feed does not stop the others.
    """
    feeds = list(iter_feed_urls())
    results = await asyncio.gather(*(_load_feed(client, url, source) for url, source in feeds))

    await declare_news_queue(broker)

    total_published = 0
    for (_url, source), items in zip(feeds, results, strict=True):
        metrics.FEED_ITEMS.labels(source=source, stage="parsed").inc(len(items))
        new_items: List[NewsItem] = []
        batch_links: set[str] = set()
        skipped = 0
        for item in items:
            link = str(item.link)
            if link in batch_links or await seen_store.is_seen(source, link):
                skipped += 1
                continue
            batch_links.add(link)
            new_items.append(item)
        metrics.FEED_ITEMS.labels(source=source, stage="skipped").inc(skipped)
        metrics.FEED_ITEMS.labels(source=source, stage="new").inc(len(new_items))

        if not new_items:
            metrics.FEED_ITEMS.labels(source=source, stage="published").inc(0)
            metrics.FEED_ITEMS.labels(source=source, stage="publish_failed").inc(0)
            logger.info("Feed source=%s: no new items", source)
            continue

        confirmed = await publish_items(broker, new_items)
        metrics.FEED_ITEMS.labels(source=source, stage="published").inc(len(confirmed))
        metrics.FEED_ITEMS.labels(source=source, stage="publish_failed").inc(
            len(new_items) - len(confirmed)
        )
        for item in confirmed:
            try:
                await seen_store.mark_seen(source, str(item.link))
            except Exception:
                logger.exception("Failed to mark seen link=%s; may be republished", item.link)

        logger.info(
            "Feed source=%s: published %d/%d new items", source, len(confirmed), len(new_items)
        )
        total_published += len(confirmed)

    logger.info("Poll complete: %d new items published", total_published)
    return total_published
