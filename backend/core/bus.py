"""The event log: a Kafka-compatible one (Redpanda) and an in-memory one with the same shape for tests.

Delivery is at least once. A consumer commits its offsets only after its work is safely stored, so a crash repeats
messages and never loses them; every consumer must therefore cope with seeing the same message twice.
Trace context travels in message headers, so one trace covers producer and consumer.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from core.tracing import inject_headers, log, span


@dataclass(frozen=True)
class Message:
    topic: str
    partition: int
    offset: int
    key: str
    value: bytes
    headers: dict[str, str] = field(default_factory=dict)


class Publisher(Protocol):
    def publish(self, topic: str, key: str, value: bytes, headers: dict[str, str] | None = None) -> None: ...
    def flush(self) -> None: ...


class Consumer(Protocol):
    def poll(self, limit: int = 500, timeout: float = 0.5) -> list[Message]: ...
    def commit(self) -> None: ...
    def close(self) -> None: ...


class Progress:
    """How far each partition is finished when messages finish out of order.

    An offset may be committed only when every message before it is done. A message that takes long therefore holds the
    committed offset back, and after a crash the messages behind it are delivered again, finished ones included.
    """

    def __init__(self) -> None:
        self._open: dict[tuple[str, int], set[int]] = {}
        self._next: dict[tuple[str, int], int] = {}

    def took(self, m: Message) -> None:
        at = (m.topic, m.partition)
        self._open.setdefault(at, set()).add(m.offset)
        self._next[at] = max(self._next.get(at, 0), m.offset + 1)

    def done(self, m: Message) -> None:
        self._open.get((m.topic, m.partition), set()).discard(m.offset)

    def forget(self, topic: str, partition: int) -> None:
        self._open.pop((topic, partition), None)
        self._next.pop((topic, partition), None)

    def owns(self, m: Message) -> bool:
        return m.offset in self._open.get((m.topic, m.partition), set())

    def safe(self) -> dict[tuple[str, int], int]:
        """The next offset to read for each partition, if this process stopped now."""
        return {at: min(self._open[at], default=n) for at, n in self._next.items()}


class MemoryBus:
    """One partition per topic. Offsets are kept per group, and an uncommitted batch is delivered again."""

    def __init__(self) -> None:
        self.topics: dict[str, list[Message]] = {}
        self.committed: dict[tuple[str, str], int] = {}

    def publish(self, topic: str, key: str, value: bytes, headers: dict[str, str] | None = None) -> None:
        sent = self.topics.setdefault(topic, [])
        sent.append(Message(topic, 0, len(sent), key, value, inject_headers() | (headers or {})))

    def flush(self) -> None:
        return None

    def consumer(self, group: str, topics: Sequence[str]) -> MemoryConsumer:
        return MemoryConsumer(self, group, tuple(topics))


class MemoryConsumer:
    def __init__(self, bus: MemoryBus, group: str, topics: tuple[str, ...]) -> None:
        self.bus, self.group, self.topics = bus, group, topics
        self.position = {t: bus.committed.get((group, t), 0) for t in topics}

    def poll(self, limit: int = 500, timeout: float = 0.5) -> list[Message]:
        out: list[Message] = []
        for t in self.topics:
            new = self.bus.topics.get(t, [])[self.position[t] :][: limit - len(out)]
            self.position[t] += len(new)
            out += new
        return out

    def commit(self) -> None:
        for t, position in self.position.items():
            self.bus.committed[(self.group, t)] = position

    def commit_to(self, offsets: dict[tuple[str, int], int]) -> None:
        for (topic, _), offset in offsets.items():
            self.bus.committed[(self.group, topic)] = offset

    def close(self) -> None:
        return None


class KafkaPublisher:
    """Idempotent producer. `flush` raises if any message was not delivered, so callers never mark lost work done."""

    def __init__(self, servers: str) -> None:
        from confluent_kafka import Producer

        self._producer = Producer({"bootstrap.servers": servers, "enable.idempotence": True, "linger.ms": 5})
        self._errors: list[str] = []

    def _delivered(self, err: Any, _: Any) -> None:
        if err is not None:
            self._errors.append(str(err))

    def publish(self, topic: str, key: str, value: bytes, headers: dict[str, str] | None = None) -> None:
        sent: Any = list((inject_headers() | (headers or {})).items())
        while True:
            try:
                self._producer.produce(topic, value=value, key=key, headers=sent, on_delivery=self._delivered)
                break
            except BufferError:  # the local queue is full: let deliveries drain, then try again
                self._producer.poll(0.2)
        self._producer.poll(0)

    def flush(self) -> None:
        left = self._producer.flush(30)
        errors, self._errors = self._errors, []
        if left or errors:
            raise RuntimeError(f"{left} messages undelivered, errors: {errors[:3]}")


class KafkaConsumer:
    def __init__(
        self,
        servers: str,
        group: str,
        topics: Sequence[str],
        on_taken_away: Callable[[str, int], None] | None = None,
        settings: dict[str, Any] | None = None,
    ) -> None:
        """`on_taken_away` is told each partition that moves to another member of the group."""
        from confluent_kafka import Consumer as Client

        self._client = Client(
            {
                "bootstrap.servers": servers,
                "group.id": group,
                "enable.auto.commit": False,
                "auto.offset.reset": "earliest",
            }
            | (settings or {})
        )

        def gone(_: Any, partitions: list[Any]) -> None:
            for p in partitions:
                if on_taken_away:
                    on_taken_away(p.topic, p.partition)

        self._client.subscribe(list(topics), on_revoke=gone)
        self._pending = False

    def poll(self, limit: int = 500, timeout: float = 0.5) -> list[Message]:
        out = []
        for m in self._client.consume(limit, timeout):
            if m.error():
                raise RuntimeError(str(m.error()))
            headers: Any = m.headers() or []
            out.append(
                Message(
                    m.topic() or "",
                    m.partition() or 0,
                    m.offset() or 0,
                    (m.key() or b"").decode(),
                    m.value() or b"",
                    {k: v.decode() for k, v in headers if v},
                )
            )
        self._pending = self._pending or bool(out)
        return out

    def commit(self) -> None:
        if self._pending:
            self._client.commit(asynchronous=False)
            self._pending = False

    def commit_to(self, offsets: dict[tuple[str, int], int]) -> None:
        """Commit exact positions. A partition that has moved to another member is refused by the broker: that member
        reads the messages again, which every consumer must cope with anyway."""
        from confluent_kafka import KafkaException, TopicPartition

        if offsets:
            try:
                self._client.commit(
                    offsets=[TopicPartition(t, p, o) for (t, p), o in offsets.items()], asynchronous=False
                )
            except KafkaException as exc:
                log(30, "offsets not committed", error=str(exc))

    def close(self) -> None:
        self._client.close()


def group_lag(servers: str, group: str, topic: str) -> int:
    """Messages of a topic that a consumer group has not finished yet."""
    from confluent_kafka import Consumer as Client
    from confluent_kafka import TopicPartition

    client = Client({"bootstrap.servers": servers, "group.id": group, "enable.auto.commit": False})
    try:
        partitions = client.list_topics(topic, timeout=5).topics[topic].partitions
        lag = 0
        for at in client.committed([TopicPartition(topic, p) for p in partitions], timeout=5):
            low, high = client.get_watermark_offsets(at, timeout=5)
            lag += high - (at.offset if at.offset >= 0 else low)
        return lag
    finally:
        client.close()


def ensure_topics(servers: str, topics: dict[str, int]) -> None:
    """Create the topics that do not exist yet, each with its number of partitions."""
    from confluent_kafka import KafkaException
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient({"bootstrap.servers": servers})
    missing = [NewTopic(t, n, 1) for t, n in topics.items() if t not in admin.list_topics(timeout=20).topics]
    for f in admin.create_topics(missing).values() if missing else ():
        try:
            f.result()
        except KafkaException as exc:
            if "ALREADY_EXISTS" not in str(exc):
                raise


def recreate_topics(servers: str, topics: Sequence[str], partitions: int = 3) -> None:
    """Delete and create topics. For local demo data only."""
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient({"bootstrap.servers": servers})
    with span("bus.recreate_topics", topics=len(topics)):
        existing = set(admin.list_topics(timeout=10).topics) & set(topics)
        if existing:
            for f in admin.delete_topics(sorted(existing), operation_timeout=20).values():
                f.result()
        wait_for(lambda: not set(admin.list_topics(timeout=10).topics) & set(topics), 20, "topics to be deleted")
        for f in admin.create_topics([NewTopic(t, partitions, 1) for t in topics]).values():
            f.result()


def wait_for(ready: Callable[[], bool], seconds: float, what: str) -> None:
    deadline = time.monotonic() + seconds
    while not ready():
        if time.monotonic() > deadline:
            raise TimeoutError(f"gave up waiting for {what}")
        time.sleep(0.2)
