"""Multilingual SpaCy NER processing for the Worker.

Input is language-agnostic. For each article the language is detected from the
text (py3langid) and a matching SpaCy pipeline is chosen from ``models``
({lang: model}); unknown languages and low-confidence detections use the
multilingual ``fallback`` model. A detection error also falls back, it never
fails the message.

All pipelines are loaded once at Worker startup (never per-message).
CPU-heavy inference runs in a worker thread via asyncio.to_thread so it does
not block the async event loop.

Labels from different models are normalized to one set: PER, ORG, LOC, MISC.
Numeric/temporal labels (DATE, CARDINAL, MONEY, ...) are dropped. Entity
occurrences are aggregated by (entity_text, label) within a single article and
the occurrence count is preserved.

Truncation policy: title and text are joined with a newline and cut to
``max_chars`` characters before detection and inference.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

logger = logging.getLogger(__name__)

_WS_RE = re.compile(r"\s+")

Entity = Tuple[str, str, int]  # (entity_text, label, count)
Detector = Callable[[str], Tuple[str, float]]  # text -> (lang, probability)

UNDETERMINED = "und"

LABEL_MAP: Dict[str, Optional[str]] = {
    "PER": "PER",
    "PERSON": "PER",
    "ORG": "ORG",
    "LOC": "LOC",
    "GPE": "LOC",
    "FAC": "LOC",
    "MISC": "MISC",
    "NORP": "MISC",
    "EVENT": "MISC",
    "PRODUCT": "MISC",
    "WORK_OF_ART": "MISC",
    "LAW": "MISC",
    "LANGUAGE": "MISC",
    "DATE": None,
    "TIME": None,
    "MONEY": None,
    "PERCENT": None,
    "QUANTITY": None,
    "ORDINAL": None,
    "CARDINAL": None,
}


def normalize_entity_text(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def normalize_label(label: str) -> Optional[str]:
    """Map a model-specific label to PER/ORG/LOC/MISC; None means drop it."""
    return LABEL_MAP.get(label, "MISC")


def make_langid_detector() -> Detector:
    from py3langid.langid import MODEL_FILE, LanguageIdentifier

    identifier = LanguageIdentifier.from_pickled_model(MODEL_FILE, norm_probs=True)

    def detect(text: str) -> Tuple[str, float]:
        lang, prob = identifier.classify(text)
        return str(lang), float(prob)

    return detect


@dataclass
class NerResult:
    language: str
    model: str
    entities: List[Entity] = field(default_factory=list)


class NERProcessor:
    """Detects the article language and runs the matching SpaCy NER pipeline."""

    def __init__(
        self,
        models: Mapping[str, str],
        fallback: str,
        max_chars: int,
        min_prob: float = 0.5,
        nlps: Optional[Mapping[str, Any]] = None,
        detector: Optional[Detector] = None,
    ) -> None:
        self.models = dict(models)
        self.fallback = fallback
        self.max_chars = max_chars
        self.min_prob = min_prob
        self._nlps: Dict[str, Any] = dict(nlps or {})
        self._detector = detector

    def load(self) -> None:
        """Load every configured SpaCy model and the detector. Called once at startup."""
        import spacy

        for model_name in dict.fromkeys([*self.models.values(), self.fallback]):
            if model_name in self._nlps:
                continue
            logger.info("Loading SpaCy model %s ...", model_name)
            self._nlps[model_name] = spacy.load(model_name)
            logger.info("SpaCy model %s loaded", model_name)
        if self._detector is None:
            self._detector = make_langid_detector()

    def detect(self, text: str) -> Tuple[str, float]:
        if self._detector is None:
            raise RuntimeError("Language detector not loaded")
        try:
            return self._detector(text)
        except Exception:
            logger.warning("Language detection failed; using fallback model", exc_info=True)
            return UNDETERMINED, 0.0

    def choose_model(self, lang: str, prob: float) -> str:
        if prob >= self.min_prob and lang in self.models:
            return self.models[lang]
        return self.fallback

    def extract_sync(self, title: str, text: str) -> NerResult:
        combined = f"{title}\n{text}"[: self.max_chars]
        if not combined.strip():
            return NerResult(language=UNDETERMINED, model="")
        lang, prob = self.detect(combined)
        model_name = self.choose_model(lang, prob)
        nlp = self._nlps.get(model_name)
        if nlp is None:
            raise RuntimeError(f"NER model {model_name} not loaded")
        doc = nlp(combined)
        counts: dict[Tuple[str, str], int] = {}
        for ent in doc.ents:
            entity_text = normalize_entity_text(ent.text)
            label = normalize_label(ent.label_)
            if not entity_text or label is None:
                continue
            key = (entity_text, label)
            counts[key] = counts.get(key, 0) + 1
        entities = [(entity_text, label, count) for (entity_text, label), count in counts.items()]
        return NerResult(language=lang, model=model_name, entities=entities)

    async def extract(self, title: str, text: str) -> NerResult:
        """Run language detection + NER on title + text without blocking the event loop."""
        return await asyncio.to_thread(self.extract_sync, title, text)
