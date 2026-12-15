"""Emotion classifier inference (quantized ONNX, CPU only).

A per-language registry maps a language code to an adapter that loads
``ml/export/<lang>/`` (quantized ONNX + ``tokenizer.json``) and returns a
calibrated distribution over the 5 core labels. Training and conversion happen
off-machine; only inference runs here.

English: ``SamLowe/roberta-base-go_emotions-onnx`` (28 independent labels).
Sigmoid -> Ekman aggregation -> calibrated temperature; see ``calibration.py``.
Roman Urdu is not wired yet (task 5) and raises ``ModelNotAvailable``.

If artifacts or packages are absent the loader raises ModelNotAvailable. It
NEVER fabricates a prediction; callers route that to the "clarify" path.

Message text is never logged here.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.emotion import LABELS
from app.emotion.calibration import (
    calibrate,
    core_log_odds,
    fine_scores,
    softmax,
    top_fine_labels,
)

_MINDMATE_DIR = Path(__file__).resolve().parents[3]
DEFAULT_EXPORT_DIR = _MINDMATE_DIR / "ml" / "export"
DEFAULT_MODELS_DIR = _MINDMATE_DIR / "ml" / "models"

__all__ = [
    "EmotionClassifier",
    "EmotionPrediction",
    "ModelNotAvailable",
    "get_classifier",
    "softmax",
]


class ModelNotAvailable(RuntimeError):
    """Raised when model artifacts, packages or the language are unavailable."""


@dataclass(frozen=True)
class EmotionPrediction:
    """Result of one classification.

    ``scores`` is the calibrated distribution over the 5 core ``LABELS``.
    ``fine_scores`` / ``fine_labels`` come from the 28-label English model and
    are for display only: the decision table sees ``label`` + ``confidence``.
    ``fine_labels`` holds up to 3 fine labels with sigmoid >= 0.3, highest first.
    """

    label: str
    confidence: float
    scores: dict[str, float] = field(default_factory=dict)
    model_version: str = "unset"
    fine_scores: dict[str, float] = field(default_factory=dict)
    fine_labels: list[str] = field(default_factory=list)


class EnglishGoEmotionsAdapter:
    """int8 GoEmotions RoBERTa: raw text -> calibrated 5-core prediction."""

    language = "en"

    def __init__(self, export_dir: Path, models_dir: Path):
        self._dir = export_dir / "en"
        self._models_dir = models_dir
        self.session: Any = None
        self._tokenizer: Any = None
        self._input_names: set[str] = set()
        self._fine_labels: list[str] = []
        self._fine_to_core: dict[str, str | None] = {}
        self._temperature = 1.0
        self.version = "unset"

    # -------------------------------------------------------------- loading
    def _read_json(self, *candidates: Path) -> dict:
        for p in candidates:
            if p.exists():
                try:
                    return json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise ModelNotAvailable(f"Cannot read {p.name}: {exc}") from exc
        names = ", ".join(str(p) for p in candidates)
        raise ModelNotAvailable(f"Required file not found (looked in: {names})")

    def load(self) -> None:
        model_path = self._dir / "model_quantized.onnx"
        tok_path = self._dir / "tokenizer.json"
        for p in (model_path, tok_path):
            if not p.exists():
                raise ModelNotAvailable(
                    f"English model file not found: {p}. "
                    "Run ml/models/fetch_models.py to download it."
                )
        # Tracked copy first so a fresh clone gets the right calibration.
        cal = self._read_json(
            self._models_dir / "en_calibration.json", self._dir / "calibration.json"
        )
        manifest = self._read_json(self._models_dir / "en_manifest.json")
        try:
            fine_labels = list(cal["fine_labels"])
            fine_to_core = dict(cal["fine_to_core"])
            temperature = float(cal["temperature"])
            max_len = int(cal["truncation_length"])
            core = list(cal["core_labels"])
            version = (
                f"{manifest['repo_id']}@{str(manifest['revision'])[:7]}+T{temperature:.3f}"
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelNotAvailable(f"Invalid English calibration/manifest: {exc}") from exc
        if core != list(LABELS) or len(fine_labels) != 28 or not temperature > 0:
            raise ModelNotAvailable("English calibration does not match the label set")

        try:
            import numpy  # noqa: F401
            import onnxruntime as ort
        except ImportError as exc:
            raise ModelNotAvailable("onnxruntime/numpy not installed (ml extra)") from exc
        try:
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ModelNotAvailable("tokenizers not installed (ml extra)") from exc

        tok = Tokenizer.from_file(str(tok_path))
        pad = self._pad_token()
        pad_id = tok.token_to_id(pad)
        if pad_id is None:
            raise ModelNotAvailable(f"pad token {pad!r} not in tokenizer vocab")
        tok.enable_truncation(max_length=max_len)
        tok.enable_padding(pad_id=pad_id, pad_token=pad)  # dynamic, as in the eval

        session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self._tokenizer = tok
        self._input_names = {i.name for i in session.get_inputs()}
        self._fine_labels = fine_labels
        self._fine_to_core = fine_to_core
        self._temperature = temperature
        self.version = version
        self.session = session  # set last: non-None means fully loaded

    def _pad_token(self) -> str:
        for fname in ("tokenizer_config.json", "special_tokens_map.json"):
            p = self._dir / fname
            if p.exists():
                try:
                    tok = json.loads(p.read_text(encoding="utf-8")).get("pad_token")
                except (OSError, ValueError):
                    continue
                if isinstance(tok, dict):
                    tok = tok.get("content")
                if tok:
                    return str(tok)
        return "<pad>"

    # ------------------------------------------------------------ inference
    def predict_from_fine_logits(self, logits: list[float]) -> EmotionPrediction:
        """28 raw logits -> calibrated 5-core prediction (+ fine scores)."""
        fine = fine_scores(logits)
        lo = core_log_odds(fine, self._fine_labels, self._fine_to_core, list(LABELS))
        probs = calibrate(lo, self._temperature)
        scores = dict(zip(LABELS, probs, strict=True))
        best = max(scores, key=scores.__getitem__)
        return EmotionPrediction(
            label=best,
            confidence=scores[best],
            scores=scores,
            model_version=self.version,
            fine_scores=dict(zip(self._fine_labels, fine, strict=True)),
            fine_labels=top_fine_labels(fine, self._fine_labels),
        )

    def predict(self, text: str) -> EmotionPrediction:
        import numpy as np

        enc = self._tokenizer.encode_batch([text])
        feed = {
            "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
        }
        feed = {k: v for k, v in feed.items() if k in self._input_names}
        logits = self.session.run(None, feed)[0][0].tolist()
        return self.predict_from_fine_logits(logits)


# language -> adapter class. Task 5 adds "roman_ur".
_REGISTRY: dict[str, type[EnglishGoEmotionsAdapter]] = {"en": EnglishGoEmotionsAdapter}


class EmotionClassifier:
    """Per-language classifier. Sessions load lazily on first use and are cached.

    Create one instance and reuse it (see ``get_classifier``): building an ONNX
    session is far slower than running it.
    """

    def __init__(self, export_dir: Path | None = None, models_dir: Path | None = None):
        self._export_dir = Path(export_dir) if export_dir is not None else DEFAULT_EXPORT_DIR
        self._models_dir = Path(models_dir) if models_dir is not None else DEFAULT_MODELS_DIR
        self._adapters: dict[str, EnglishGoEmotionsAdapter] = {}
        self._lock = threading.Lock()

    def _adapter(self, language: str) -> EnglishGoEmotionsAdapter:
        adapter = self._adapters.get(language)
        if adapter is not None:
            return adapter
        cls = _REGISTRY.get(language)
        if cls is None:
            raise ModelNotAvailable(
                f"No emotion model for language '{language}' yet. "
                f"Available: {sorted(_REGISTRY)}"
            )
        with self._lock:
            adapter = self._adapters.get(language)
            if adapter is None:
                adapter = cls(self._export_dir, self._models_dir)
                adapter.load()  # raises ModelNotAvailable; nothing cached on failure
                self._adapters[language] = adapter
        return adapter

    def predict_from_logits(self, logits: list[float]) -> EmotionPrediction:
        """Softmax over 5 core logits (kept for backward compatibility)."""
        probs = softmax(logits)
        scores = dict(zip(LABELS, probs, strict=True))
        best = max(scores, key=scores.__getitem__)
        return EmotionPrediction(
            label=best,
            confidence=scores[best],
            scores=scores,
            model_version="core-logits",
        )

    def predict(self, text: str, *, language: str = "en") -> EmotionPrediction:
        """Classify raw text. Raises ModelNotAvailable if the language has no
        usable model (missing files, missing packages, or not yet supported)."""
        return self._adapter(language).predict(text)


_shared: EmotionClassifier | None = None
_shared_lock = threading.Lock()


def get_classifier() -> EmotionClassifier:
    """Process-wide classifier; the ONNX session is built once, on first use."""
    global _shared
    if _shared is None:
        with _shared_lock:
            if _shared is None:
                _shared = EmotionClassifier()
    return _shared
