"""Prometheus metrics for the Worker.

A private CollectorRegistry keeps the worker's series separate from the
monitor's. Labels are bounded: ``model`` comes from the configured NER model
map, ``language`` from the detector's fixed language set, and ``outcome`` is a
code constant. Never label by link, title or the message ``source`` (it comes
from the payload and is unbounded).

``worker_messages_total`` counts processing *attempts*: a transient DB failure
increments ``outcome="db_error"`` on every redelivery, and the message may
still be stored later. Counter names are declared without the ``_total``
suffix; prometheus_client exports them as ``<name>_total``.
"""

from __future__ import annotations

import logging
from typing import Any, Optional, Tuple

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    start_http_server,
)

logger = logging.getLogger(__name__)

REGISTRY = CollectorRegistry()

MESSAGES = Counter(
    "worker_messages",
    "Message processing attempts by outcome (attempts, not final messages)",
    ["outcome"],
    registry=REGISTRY,
)

IN_FLIGHT = Gauge(
    "worker_messages_in_flight",
    "Messages currently being processed",
    registry=REGISTRY,
)

NER_DURATION = Histogram(
    "worker_ner_duration_seconds",
    "Language detection + NER duration in seconds",
    registry=REGISTRY,
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

DB_DURATION = Histogram(
    "worker_db_duration_seconds",
    "PostgreSQL write duration in seconds",
    registry=REGISTRY,
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5),
)

ENTITIES = Histogram(
    "worker_entities_per_news",
    "Entities stored per newly inserted news item",
    registry=REGISTRY,
    buckets=(0, 1, 2, 3, 5, 8, 13, 21, 50),
)

NER_MODEL = Counter(
    "worker_ner_model",
    "NER model chosen per processed message",
    ["model"],
    registry=REGISTRY,
)

NER_LANGUAGE = Counter(
    "worker_ner_language",
    "Detected article language per processed message",
    ["language"],
    registry=REGISTRY,
)

# prometheus_client returns (server, thread).
Exporter = Tuple[Any, Any]


def start_exporter(port: int) -> Optional[Exporter]:
    """Start the metrics HTTP server; a bind failure must not stop ingestion."""
    try:
        server, thread = start_http_server(port, registry=REGISTRY)
    except OSError:
        logger.exception("Metrics exporter could not bind :%d; continuing without it", port)
        return None
    logger.info("Worker metrics exporter listening on :%d/metrics", port)
    return server, thread


def stop_exporter(exporter: Optional[Exporter]) -> None:
    """Stop the exporter started by :func:`start_exporter`, if any."""
    if exporter is None:
        return
    server, thread = exporter
    server.shutdown()
    server.server_close()
    thread.join(timeout=1)
