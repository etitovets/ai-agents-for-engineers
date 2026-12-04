"""Prometheus metrics for the Monitor.

A private CollectorRegistry keeps the monitor's series separate from the
worker's (they are separate processes in production and separate modules in
tests). Labels are deliberately bounded: ``source`` comes from FEED_URLS and
all other label values are fixed constants. Never label by link or title.

Counter names are declared without the ``_total`` suffix; prometheus_client
exports them as ``<name>_total``.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

REGISTRY = CollectorRegistry()

FEED_FETCH = Counter(
    "monitor_feed_fetch",
    "Feed fetch attempts by source and outcome",
    ["source", "outcome"],
    registry=REGISTRY,
)

FEED_FETCH_DURATION = Histogram(
    "monitor_feed_fetch_duration_seconds",
    "Feed download duration in seconds by source",
    ["source"],
    registry=REGISTRY,
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20),
)

FEED_ITEMS = Counter(
    "monitor_feed_items",
    "Feed items by source and processing stage",
    ["source", "stage"],
    registry=REGISTRY,
)

LAST_FEED_SUCCESS = Gauge(
    "monitor_last_feed_success_timestamp_seconds",
    "Unix time of the last successful fetch+parse per source",
    ["source"],
    registry=REGISTRY,
)

POLLS = Counter(
    "monitor_polls",
    "Poll runs by trigger and outcome",
    ["trigger", "outcome"],
    registry=REGISTRY,
)

POLL_DURATION = Histogram(
    "monitor_poll_duration_seconds",
    "Poll duration in seconds (includes lock wait for /refresh)",
    ["trigger"],
    registry=REGISTRY,
    buckets=(0.1, 0.5, 1, 2.5, 5, 10, 30, 60),
)

LAST_POLL = Gauge(
    "monitor_last_poll_timestamp_seconds",
    "Unix time of the last successful poll",
    registry=REGISTRY,
)

LAST_POLL_NEW_ITEMS = Gauge(
    "monitor_last_poll_new_items",
    "Items published in the last successful poll",
    registry=REGISTRY,
)
