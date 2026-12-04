# Broker choice: RabbitMQ

Status: accepted (draft write-up of an existing decision).

## Context

The monitor produces at most a few hundred to a few thousand small JSON messages per poll
(about 700 on a cold start, tens per 5-minute poll after that). The worker is CPU-bound (spaCy)
and must be scalable on its own. Requirements:

- durable messages that survive broker restarts;
- per-message acknowledgement with reject / requeue;
- publisher confirms, so the monitor can mark items seen only after the broker has them;
- first-class FastStream support (both services use FastStream);
- simple single-node operation in Docker Compose.

## Decision

RabbitMQ 3 (`rabbitmq:3-management`), one durable classic queue `news.incoming` on the default
exchange, persistent messages, publisher confirms, FastStream `RabbitBroker` on both sides.

## Options considered

| Option | Pros | Cons for this project |
|--------|------|-----------------------|
| **RabbitMQ** | Per-message ack/nack/reject, durable queues, publisher confirms, DLX available, mature FastStream integration, management UI | Another stateful container; requeue counting is not built in (FastStream counts in memory) |
| Redis Streams | Often already present; consumer groups, `XACK`; lightweight | Durability depends on AOF/RDB settings; pending-entry handling and retries are manual; no native DLQ |
| NATS JetStream | Very light, fast, `MaxDeliver` redelivery limit built in, FastStream support | Less familiar to the team; persistence/stream config is another thing to learn; fewer operational tools in our stack |
| Kafka | Replay, high throughput, partitioned scaling | Heavy for this volume (broker + KRaft); offset-based commit makes per-message reject/requeue awkward |
| Postgres as a queue (`SKIP LOCKED`) | No extra service; transactional with storage | Couples the monitor to the DB; polling load; loses the clean service boundary |

## Consequences (what we pay)

- One more stateful service plus volume `rabbitmq_data` to run and back up.
- No dead-letter queue configured yet: rejected messages are logged and dropped.
- The retry limit (`WORKER_MAX_RETRIES`) is counted in worker memory by `message_id`; it resets
  on restart. A quorum queue with `x-delivery-limit`, or DLX, would fix this.
- Ordering is not guaranteed once the worker has more than one consumer or requeues; nothing
  depends on ordering.

## Revisit when

- the pipeline needs replay of historical messages (consider Kafka/JetStream);
- multiple monitor replicas or multi-node HA are required (quorum queues, or another broker);
- rejected-message loss becomes unacceptable (add DLX first — cheaper than switching).
