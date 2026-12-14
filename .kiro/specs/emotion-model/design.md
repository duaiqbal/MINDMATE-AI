# Emotion Model Phase — Design

## Architecture decision: per-language models

**Decision:** train two separate models — one for `en`, one for `roman_ur`.

**Rationale:**
- The two languages are fundamentally different: `en` is English Reddit comments
  (GoEmotions), `roman_ur` is Roman Urdu WhatsApp/social-media text
  (RUEmoCorp). Pooling them into one multilingual model risks cross-language
  interference and obscures per-language evaluation.
- `en` is heavily imbalanced (`fear_anxiety` only ~541 train / 72 val / 80
  test), while `roman_ur` is balanced (~3000/class train). A single model would
  need to handle both distributions; per-language models can each apply
  class-weighting tuned to their own distribution.
- Product rules (product.md) require per-language metrics with 95% CIs, never
  pooled. Per-language models align with that requirement and make eval
  unambiguous.

**Trade-offs:**
- Two models means two sets of ONNX artifacts (~50–100 MB each) and two
  tokenizer loads at inference time. Acceptable: the backend selects by detected
  language once per message, and CPU inference with quantized int8 ONNX is fast
  enough for real-time chat.
- Maintenance: updating one language requires only re-exporting that model.

**Reversibility:** if the owner later wants a single multilingual model (e.g. to
handle code-mixed text), the notebook can be rewritten and the backend wiring
adjusted to load one model for all languages. The interface
(`EmotionClassifier.predict(text)`) does not change.

## Model selection

| Language | Pretrained backbone | Reason |
|----------|---------------------|--------|
| `en` | `distilbert-base-uncased` | Small (66M params), fast, proven on English text classification (GoEmotions-like tasks). Uncased is appropriate for social-media text. Confirmed present on HuggingFace Hub. |
| `roman_ur` | `xlm-roberta-base` | Multilingual (covers 100 languages including Latin-script text); 125M params. Roman Urdu is Latin-script, so a multilingual model trained on diverse scripts is more robust than an English-only model. Confirmed present on HuggingFace Hub. |

**Fine-tuning:** both are fine-tuned for 5-class classification (output head
replaced) on the MindMate train split, with class weighting from the train-split
label distribution.

**[VERIFY] items:** exact model card URLs, license compatibility (both are
Apache-2.0 or MIT per HuggingFace Hub, but the notebook author confirms this in
Colab).

## Training procedure (per language)

1. **Load data:** `emotion_{lang}.jsonl` (train/val/test in one file, split by
   the `split` column) and `emotion_{lang}.test.FROZEN.jsonl` (frozen test).
   Assert the frozen test row count matches the test rows in the main file.
2. **Tokenize:** `AutoTokenizer.from_pretrained(backbone)`, `max_length=128`,
   truncation. No padding in the dataset; Trainer handles batching.
3. **Class weighting:** compute from the train split:
   `weight[i] = total / (n_classes * count[i])`. Pass to a custom `Trainer`
   subclass that applies `nn.CrossEntropyLoss(weight=...)`.
4. **Train:** `TrainingArguments` with `num_train_epochs=3`,
   `per_device_train_batch_size=32`, `learning_rate=2e-5`, `seed=42`,
   `eval_strategy="epoch"`, `save_strategy="epoch"`,
   `load_best_model_at_end=True`, `metric_for_best_model="macro_f1"`. The
   Trainer evaluates on the `val` split every epoch and loads the best
   checkpoint.
5. **Final eval:** run `Trainer.predict(test_ds)` on the frozen test split.
   Compute accuracy (Wilson 95% CI), macro-F1 (bootstrap 95% CI with 1000
   iterations), and per-class F1 (via `sklearn.metrics.classification_report`).
   Always report `n` and the CI method.
6. **Export ONNX:** save the best checkpoint, load it with
   `optimum.onnxruntime.ORTModelForSequenceClassification`, export to ONNX,
   quantize to int8 with `onnxruntime.quantization.quantize_dynamic`. Save to
   `ml/export/emotion_{lang}_int8.onnx`.
7. **Save tokenizer + version:** tokenizer to `ml/export/{lang}_tokenizer/`;
   write `ml/export/model_version.txt` with one line per language:
   `{lang}: emotion-{lang}-0.1.0`.

**[VERIFY] / UNVERIFIED items in the notebook:** pinned versions of
transformers, torch, datasets, optimum, onnxruntime; the exact
`ORTModelForSequenceClassification` API (optimum versions vary); the exact
`quantize_dynamic` signature (onnxruntime versions vary);
`eval_strategy`/`evaluation_strategy` (transformers >=4.46 uses `eval_strategy`;
older versions use `evaluation_strategy`).

## Backend inference wiring

**Current state** (`backend/app/emotion/classifier.py`):
- `EmotionClassifier` defines the label taxonomy (`LABELS = (joy, sadness,
  fear_anxiety, anger, neutral)`), the `EmotionPrediction` dataclass, and the
  `predict()` signature.
- `predict()` raises `ModelNotAvailable` by design (the skeleton expects ONNX
  artifacts that don't exist yet).
- `predict_from_logits([...])` (synthetic path) works and is used by property
  tests.

**Changes needed (EM2):**
- Add per-language model paths as class attributes:
  `_MODEL_PATHS = {"en": _EXPORT_DIR / "emotion_en_int8.onnx", ...}`.
- Add per-language tokenizer paths:
  `_TOKENIZER_PATHS = {"en": _EXPORT_DIR / "en_tokenizer", ...}`.
- In `_ensure_loaded()`, check if the model for the requested language exists.
  If not, raise `ModelNotAvailable`. If yes, lazy-import `onnxruntime` and
  `transformers.AutoTokenizer`, load the session + tokenizer, and cache them in
  instance attributes (e.g. `self._sessions = {}`).
- In `predict(text)`, call `identify(text)` to get the detected language, then
  tokenize with the language's tokenizer, run `session.run(...)`, apply softmax
  via `predict_from_logits`, and return the `EmotionPrediction`.

**Lazy import:** `onnxruntime` is imported inside `_ensure_loaded()` so the
skeleton tests (which don't have `onnxruntime` installed) can still collect and
pass. `try: import onnxruntime ... except ImportError: raise
ModelNotAvailable(...)`.

**Model versioning:** read `ml/export/model_version.txt` once and cache it. Each
`EmotionPrediction` includes `model_version` for provenance logging.

## Evaluation metrics + CI methodology

**Accuracy:**
- Wilson score interval (95%, z=1.96). Correct for small `n` and extreme
  proportions. Formula:
  `(p + z²/(2n) ± z·sqrt(p(1-p)/n + z²/(4n²))) / (1 + z²/n)`.
- Always show `n` and the interval, never just the point estimate.

**Macro-F1:**
- Average of per-class F1, treating all classes equally (appropriate given the
  imbalance in `en` and the product rule that no emotion is "more important").
- Bootstrap CI (1000 iterations, percentile method, seed=42). Resample the
  (y_true, y_pred) pairs with replacement, compute macro-F1 per resample, take
  the 2.5th and 97.5th percentiles.

**Per-class F1:**
- Via `sklearn.metrics.classification_report`. Shown in the eval reports
  (EM5) so the `en` `fear_anxiety` weakness is documented, not hidden in a
  macro average.

**Never pooled:** the notebook prints per-language results separately; the eval
reports are separate files; the backend logs `language` with every prediction.
No "overall" or "combined" metric exists.

## Threshold tuning (EM4)

**Current `config/thresholds.yaml`:**
```yaml
version: "thresholds-0.1.0"
clarify: 0.65
```

**Tuning procedure (on the validation split only):**
- After training, take the val-split predictions (`Trainer` stores them) and
  compute the confidence distribution (max softmax probability).
- Plot or tabulate: confidence vs. correctness. Choose a threshold where
  predictions below it have unacceptable accuracy or where the strategy ("ask
  the user") makes product sense.
- The notebook or a separate tuning script documents the chosen threshold and
  writes `config/thresholds.yaml`.
- **Never tune on the test split.** The frozen test is for final reporting only.

**Reasoning gate usage:** the reasoning engine reads the threshold and routes:
`if confidence < threshold: strategy = "clarify"`. The provenance log records
`threshold_version` so the decision is reproducible.

## Export layout (documented for EM2)

```
ml/export/
  emotion_en_int8.onnx              # quantized int8 ONNX for en
  en_tokenizer/                     # AutoTokenizer.save_pretrained output
    tokenizer_config.json
    vocab.txt / sentencepiece.model / ...
  emotion_roman_ur_int8.onnx        # quantized int8 ONNX for roman_ur
  roman_ur_tokenizer/
    tokenizer_config.json
    ...
  model_version.txt                 # one line per language: "en: emotion-en-0.1.0"
  requirements_used.json            # library versions (reproducibility)
  eval_results.json                 # per-language test metrics from the notebook
```

The backend reads this layout in `_ensure_loaded()`. The eval reports (EM5) also
reference `eval_results.json`.

## Non-functional requirements

**Performance:** quantized int8 ONNX on CPU should run inference for one message
in <200 ms (hypothesis; measure after wiring). If p95 latency breaches an agreed
SLA, optimize then (e.g. batch inference, model distillation, or caching). Not a
blocker for the cut-line phase.

**Model size:** each quantized model is ~25–50 MB (hypothesis; confirm after
export). Total export directory ~100–200 MB including tokenizers. Acceptable for
local storage and Colab download.

**Reproducibility:** every analysis log records `model_version`,
`threshold_version`, and `normalizer_version` (the orchestrator already does
this; EM4 adds threshold). The notebook records all library versions in
`requirements_used.json`. The frozen test-set sha256 is in
`docs/data_manifest.md`. Together these make eval results reproducible.

**Failure modes + degradation:**
- Model files absent → `ModelNotAvailable` → orchestrator routes to the
  `clarify` strategy (safe fallback; reasoning gate already handles missing
  emotion).
- ONNX session fails to load → same as absent (raise `ModelNotAvailable`).
- Unknown language (not `en` or `roman_ur`) → `ModelNotAvailable` or a default
  assumption (document in the backend code; likely raise, so the orchestrator
  clarifies).

## Testing strategy

**Unit tests (backend/tests/test_emotion_classifier.py):**
- Synthetic-logit path (`predict_from_logits([...])`) — no real model needed,
  tests the softmax + argmax + score-dict logic. Already exist; must still pass.
- Real-inference path (EM3) — requires exported ONNX. Test: load each model,
  tokenize a known sample, run `session.run`, check output shape is (1, 5),
  check predicted label is valid, check confidence in [0, 1]. Guarded by a
  fixture that skips if models are absent (so skeleton tests remain runnable).

**Integration test (optional, EM3):**
- End-to-end: `orchestrator.respond(user_text)` → language ID → emotion predict
  → reasoning gate → LLM → validator. Check that `emotion` and `confidence` are
  logged in the provenance. Not blocking for EM2/EM3, but useful for verifying
  the wiring.

**Notebook structural validation (EM1):**
- `nbformat.read(..., as_version=4)` — confirms the `.ipynb` is valid JSON.
- Grep/assert that critical strings are present: `LABELS =`, `test.FROZEN`,
  `emotion_{lang}_int8.onnx`, `model_version.txt`, `never pooled`, `val ONLY`.
  Done manually or in a test script.

**No local training tests:** the notebook is executed in Colab by the owner, not
in CI. CI only validates the notebook structure and the exported ONNX (once the
owner uploads the artifacts).

## Open questions / [VERIFY] items

- Exact library versions (transformers, optimum, onnxruntime) in Colab at
  training time. The notebook marks these [VERIFY] and the owner confirms
  against PyPI / HuggingFace docs when running the notebook.
- Whether class weighting alone is sufficient for `en` `fear_anxiety` (541
  train), or whether additional techniques (oversampling, synthetic data, focal
  loss) are needed. Hypothesis: class weighting + honest per-class reporting;
  defer synthetic data until per-class F1 shows need.
- Actual test metrics (accuracy, macro-F1, per-class F1) with CIs: only
  measurable after training. The design assumes they will be "acceptable" (no
  hard threshold defined; product judgment call based on the eval reports).
- Whether the `clarify` threshold (0.65) is appropriate. Tuned on val; adjusted
  if field use shows too many or too few clarify prompts.
