"""Worker tests: language routing, NER aggregation, ack/reject policy, handler wiring."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from faststream.exceptions import RejectMessage
from faststream.rabbit import TestRabbitBroker
from faststream.rabbit.message import RabbitMessage
from pydantic import ValidationError

from news_pipeline.schemas import NewsItem
from news_pipeline.transport import news_queue
from news_pipeline.worker import app as worker_app
from news_pipeline.worker.ner import NERProcessor, normalize_label


class FakeEntity:
    def __init__(self, text: str, label: str) -> None:
        self.text = text
        self.label_ = label


class FakeDoc:
    def __init__(self, ents):
        self.ents = ents


class FakeNlp:
    """Deterministic NER: tags every known word found in the input."""

    LEXICON = {
        "Путин": "PER",
        "Газпром": "ORG",
        "Москва": "LOC",
        "Biden": "PERSON",
        "London": "GPE",
        "Monday": "DATE",
    }

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, text: str) -> FakeDoc:
        self.calls.append(text)
        ents = []
        for token in text.replace("\n", " ").split(" "):
            word = token.strip(".,")
            if word in self.LEXICON:
                ents.append(FakeEntity(word, self.LEXICON[word]))
        return FakeDoc(ents)


class FakeRepo:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[NewsItem, list]] = []

    async def insert_news_and_entities(self, item, entities) -> bool:
        self.calls.append((item, entities))
        if self.error:
            raise self.error
        return True


MODELS = {"ru": "ru-fake", "en": "en-fake"}
FALLBACK = "xx-fake"


def fixed_detector(lang: str, prob: float = 1.0):
    return lambda text: (lang, prob)


def make_ner(
    nlp=None, max_chars: int = 10_000, detector=None, nlps=None, min_prob: float = 0.5
) -> NERProcessor:
    shared = nlp or FakeNlp()
    return NERProcessor(
        MODELS,
        FALLBACK,
        max_chars,
        min_prob,
        nlps=nlps or {name: shared for name in (*MODELS.values(), FALLBACK)},
        detector=detector or fixed_detector("ru"),
    )


def per_model_nlps() -> dict[str, FakeNlp]:
    return {name: FakeNlp() for name in (*MODELS.values(), FALLBACK)}


async def test_ner_runs_on_title_and_text_and_aggregates_counts():
    ner = make_ner()
    result = await ner.extract("Путин и Газпром", "Путин  приехал в Москва.")

    assert result.language == "ru"
    assert result.model == "ru-fake"
    assert sorted(result.entities) == [
        ("Газпром", "ORG", 1),
        ("Москва", "LOC", 1),
        ("Путин", "PER", 2),
    ]


@pytest.mark.parametrize(
    ("lang", "prob", "expected_model"),
    [
        ("ru", 0.99, "ru-fake"),
        ("en", 0.99, "en-fake"),
        ("de", 0.99, FALLBACK),
        ("en", 0.2, FALLBACK),
    ],
    ids=["ru", "en", "unknown-language", "low-confidence"],
)
async def test_ner_routes_to_model_by_language(lang, prob, expected_model):
    nlps = per_model_nlps()
    ner = make_ner(nlps=nlps, detector=fixed_detector(lang, prob))

    result = await ner.extract("title", "text")

    assert result.model == expected_model
    assert result.language == lang
    assert [name for name, nlp in nlps.items() if nlp.calls] == [expected_model]


async def test_ner_detection_error_uses_fallback():
    def broken_detector(text):
        raise ValueError("detector crashed")

    nlps = per_model_nlps()
    result = await make_ner(nlps=nlps, detector=broken_detector).extract("title", "text")

    assert result.model == FALLBACK
    assert result.language == "und"
    assert len(nlps[FALLBACK].calls) == 1


async def test_ner_normalizes_labels_and_drops_numeric():
    ner = make_ner(detector=fixed_detector("en"))
    result = await ner.extract("Biden in London", "on Monday.")

    assert sorted(result.entities) == [("Biden", "PER", 1), ("London", "LOC", 1)]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("PER", "PER"),
        ("PERSON", "PER"),
        ("GPE", "LOC"),
        ("FAC", "LOC"),
        ("ORG", "ORG"),
        ("NORP", "MISC"),
        ("MISC", "MISC"),
        ("SOMETHING_NEW", "MISC"),
        ("DATE", None),
        ("CARDINAL", None),
    ],
)
def test_normalize_label(raw, expected):
    assert normalize_label(raw) == expected


def test_load_reuses_injected_models_and_detector():
    ner = make_ner()
    ner.load()  # everything injected: must not import or load real models
    assert ner.choose_model("en", 0.9) == "en-fake"


async def test_ner_normalizes_entity_whitespace():
    class SpacedNlp:
        def __call__(self, text):
            return FakeDoc(
                [FakeEntity("Владимир\n  Путин", "PER"), FakeEntity("Владимир Путин", "PER")]
            )

    result = await make_ner(SpacedNlp()).extract("t", "x")
    assert result.entities == [("Владимир Путин", "PER", 2)]


async def test_ner_truncates_input():
    nlp = FakeNlp()
    await make_ner(nlp, max_chars=10).extract("Заголовок", "очень длинный текст статьи")
    assert len(nlp.calls[0]) == 10


async def test_ner_empty_input_skips_model():
    nlp = FakeNlp()
    result = await make_ner(nlp).extract("", " ")
    assert result.entities == []
    assert nlp.calls == []


@pytest.fixture(scope="module")
def real_ner():
    for module in ("ru_core_news_sm", "en_core_web_sm", "xx_ent_wiki_sm", "py3langid"):
        pytest.importorskip(module)
    ner = NERProcessor(
        {"ru": "ru_core_news_sm", "en": "en_core_web_sm"}, "xx_ent_wiki_sm", 10_000, 0.5
    )
    ner.load()
    return ner


@pytest.mark.parametrize(
    ("title", "text", "language", "model"),
    [
        ("Путин в Москве", "Глава Газпрома Алексей Миллер.", "ru", "ru_core_news_sm"),
        (
            "Joe Biden visited London",
            "The US president met Microsoft executives on Monday to discuss the new trade "
            "agreement with the United Kingdom.",
            "en",
            "en_core_web_sm",
        ),
        (
            "Angela Merkel besuchte Paris",
            "Sie traf Vertreter von Siemens in Frankreich.",
            "de",
            "xx_ent_wiki_sm",
        ),
    ],
    ids=["ru", "en", "de-fallback"],
)
def test_ner_with_real_models(real_ner, title, text, language, model):
    result = real_ner.extract_sync(title, text)

    assert result.language == language
    assert result.model == model
    labels = {label for _, label, _ in result.entities}
    assert "PER" in labels
    assert labels <= {"PER", "ORG", "LOC", "MISC"}


def test_message_validation():
    with pytest.raises(ValidationError):
        NewsItem.model_validate({"source": "x", "title": "t", "link": "not-a-url", "text": "a"})


async def test_process_news_stores_entities(news_item):
    repo = FakeRepo()
    assert await worker_app.process_news(news_item, make_ner(), repo) is True
    item, entities = repo.calls[0]
    assert item == news_item
    assert ("Путин", "PER", 2) in entities


async def test_process_news_ner_failure_rejects_without_db_write(news_item):
    class BrokenNlp:
        def __call__(self, text):
            raise RuntimeError("model crashed")

    repo = FakeRepo()
    with pytest.raises(RejectMessage):
        await worker_app.process_news(news_item, make_ner(BrokenNlp()), repo)
    assert repo.calls == []


async def test_process_news_db_failure_propagates_for_redelivery(news_item):
    repo = FakeRepo(error=ConnectionError("db down"))
    with pytest.raises(ConnectionError):
        await worker_app.process_news(news_item, make_ner(), repo)


@pytest.fixture
async def worker_broker(monkeypatch):
    repo = FakeRepo()
    monkeypatch.setattr(worker_app.state, "ner", make_ner())
    monkeypatch.setattr(worker_app.state, "repo", repo)
    async with TestRabbitBroker(worker_app.broker) as broker:
        yield broker, repo


async def test_subscriber_consumes_typed_message(worker_broker, news_item):
    broker, repo = worker_broker
    await broker.publish(news_item, queue=news_queue())

    assert len(repo.calls) == 1
    assert repo.calls[0][0] == news_item
    worker_app.handle_news.mock.assert_called_once()


async def test_subscriber_rejects_invalid_payload(worker_broker, monkeypatch):
    broker, repo = worker_broker
    rejected: list[str] = []

    async def record_reject(self, **kwargs):
        rejected.append(self.message_id)

    monkeypatch.setattr(RabbitMessage, "reject", record_reject)
    await broker.publish(
        {"source": "x", "title": "t", "published_at": datetime.now(timezone.utc).isoformat()},
        queue=news_queue(),
        message_id="bad-1",
    )
    assert rejected == ["bad-1"]
    assert repo.calls == []
