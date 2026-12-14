# Emotion Model Phase — Requirements

## Goal

Train per-language emotion classifiers on the frozen datasets and export
quantized ONNX artifacts so the backend classifier stops raising
`ModelNotAvailable` and can predict emotion labels with calibrated confidence
from user text.

This is the **cut-line phase** (product.md): everything optional gets dropped if
behind schedule after this. The thin-slice core system needs emotion inference.

## Context

- Phase 0 foundation is complete (backend, frontend, DB with RLS, CI).
- The emotion data pipeline (`ml/data/`) has fetched, processed, and frozen test
  sets for `en` (GoEmotions, Apache-2.0) and `roman_ur` (RUEmoCorp,
  CC-BY-4.0). Test-set sha256 hashes are recorded in `docs/data_manifest.md`
  and verified in Task 1 of the prior conversation.
- The backend emotion classifier (`backend/app/emotion/classifier.py`) is a
  skeleton: it defines the 5-label taxonomy (`joy, sadness, fear_anxiety, anger,
  neutral`) and the `predict()` signature, but raises `ModelNotAvailable` by
  design until ONNX artifacts are exported and wired.
- Training must run in Colab/Kaggle (GPU) per tech.md (dev machine is CPU-only;
  no local CUDA, no local training).

## Out of scope for this phase

- Calibration beyond basic softmax confidence (post-hoc recalibration is a later
  hypothesis if confidence proves miscalibrated on held-out data).
- Real-time inference optimization (quantized int8 ONNX + CPU is the baseline;
  if p95 latency breaches an agreed SLA, optimize then).
- Multi-task models (e.g. joint emotion + nuance). Single-task only.
- Urdu-script support (removed from scope; `roman_ur` only).

## Assumptions

1. The owner can run Jupyter notebooks in Google Colab with GPU runtime (T4 or
   better) and sufficient quota for fine-tuning two small transformer models
   (~3 epochs each, <1 hour combined).
2. HuggingFace Hub models (`distilbert-base-uncased`, `xlm-roberta-base`) and
   the `transformers`, `optimum`, and `onnxruntime` libraries are accessible
   from Colab (not blocked by network policy).
3. The frozen test sets' sha256 hashes remain unchanged (verified in the prior
   task); if a hash drifts, the freeze is broken and all test numbers are void.
4. Exact pinned versions of `transformers`, `torch`, `datasets`, `scikit-learn`,
   `optimum`, `onnxruntime` will be confirmed in Colab at training time and
   recorded for reproducibility (marked [VERIFY] in the notebook).

## Unknowns to resolve (not invented here)

- Actual per-language test accuracy + macro-F1 + per-class F1 with 95% CIs: only
  measurable after training.
- The exact Colab runtime library versions (transformers/optimum API changes
  across versions). The notebook marks version-dependent APIs as [VERIFY] so the
  owner confirms them in Colab against official docs.
- Whether class weighting alone is sufficient for the `en` imbalance, or whether
  oversampling / synthetic data for `fear_anxiety` is needed (hypothesis: class
  weighting + report per-class F1 honestly; defer synthetic data until
  per-class F1 shows need).

---

## Requirements (EARS)

### EM1 — Training notebook: per-language models + ONNX export

**User story:** As a model developer, I want a reproducible training notebook
that trains per-language emotion classifiers and exports quantized ONNX, so that
the backend can load them for CPU inference.

- WHEN the notebook is run in Colab, THEN it SHALL load the processed JSONL
  files (`emotion_en.jsonl`, `emotion_roman_ur.jsonl`, and the corresponding
  `.test.FROZEN.jsonl` files) per the data contract in `docs/data_manifest.md`.
- For EACH language (`en`, `roman_ur`), the notebook SHALL:
  - Fine-tune a pretrained transformer on the `train` split with class weighting
    computed from the train-split label distribution.
  - Tune hyperparameters (if any) on the `val` split ONLY. The frozen test split
    SHALL NOT be used for training or tuning.
  - Evaluate on the frozen test split and report: accuracy (with Wilson 95% CI),
    macro-F1 (with bootstrap 95% CI), per-class F1, and sample size `n`.
  - Export a quantized int8 ONNX model to `ml/export/emotion_{lang}_int8.onnx`,
    save the tokenizer to `ml/export/{lang}_tokenizer/`, and record the model
    version in `ml/export/model_version.txt`.
- The exported ONNX output logits SHALL be in the exact order defined by
  `backend/app/emotion/LABELS`: `(joy, sadness, fear_anxiety, anger, neutral)`,
  so that the backend's `zip(LABELS, probs)` mapping is correct.
- The notebook SHALL record all library versions used (transformers, torch,
  datasets, scikit-learn, optimum, onnxruntime, numpy) in
  `ml/export/requirements_used.json` for reproducibility.
- Metrics SHALL be reported per language with sample sizes and 95% confidence
  intervals. The two languages SHALL NOT be pooled into one headline metric.
- **Acceptance:** a valid `.ipynb` exists at `ml/notebooks/train_emotion.ipynb`;
  nbformat validation succeeds; the data-loading cells reference the exact
  processed schema; eval cells compute per-language CIs; export cells write two
  int8 ONNX files + tokenizers + `model_version.txt`.
- **Verification (structural, CPU-only):** `python -c "import nbformat;
  nbformat.read('mindmate/ml/notebooks/train_emotion.ipynb', as_version=4)"`
  succeeds. The notebook is authored but NOT executed on the dev machine (no
  local training per tech.md). The owner executes it in Colab.

### EM2 — Backend: per-language ONNX selection + real inference

**User story:** As the backend orchestrator, I want the `EmotionClassifier` to
load the correct per-language model and return a real prediction, so that the
chat pipeline can route by emotion with calibrated confidence.

- WHEN the backend calls `EmotionClassifier.predict(text)` and the detected
  language is `en` or `roman_ur`, THEN the classifier SHALL:
  - Load the corresponding ONNX model (`ml/export/emotion_{lang}_int8.onnx`) and
    tokenizer (`ml/export/{lang}_tokenizer/`) using `onnxruntime`
    `CPUExecutionProvider` (no CUDA).
  - Tokenize the input text, run the ONNX session, apply softmax to the logits,
    and return an `EmotionPrediction` with `label` (argmax), `confidence` (max
    probability), `scores` (dict mapping all 5 labels to probabilities), and
    `model_version` (from `ml/export/model_version.txt`).
- IF the ONNX model files are absent, THEN the classifier SHALL raise
  `ModelNotAvailable` with a clear message (preserving the safe-degradation
  contract from Phase 0).
- The classifier SHALL remain import-light: `onnxruntime` is imported lazily on
  first load, so the skeleton tests (which don't have ONNX deps installed) still
  run.
- **Acceptance:** with models present, `predict(text)` returns a real
  `EmotionPrediction`; with models absent, it raises `ModelNotAvailable`;
  `predict_from_logits([...])` (synthetic-logit path) still works.
- **Verification:** `pytest backend/tests/test_emotion_classifier.py -q` passes.

### EM3 — Real-inference tests

**User story:** As a maintainer, I want tests that verify the exported ONNX
models produce valid outputs, so that deployment regressions are caught in CI.

- A test SHALL load each exported ONNX model (`emotion_en_int8.onnx`,
  `emotion_roman_ur_int8.onnx`) with `CPUExecutionProvider` and confirm:
  - The model loads without error.
  - The output shape is `(batch_size, 5)` (5 labels).
  - For a known sample input, the predicted label is one of the 5 valid labels
    and the confidence is in `[0.0, 1.0]`.
- The existing synthetic-logit property tests (which don't need a real model)
  SHALL remain and continue to pass.
- **Acceptance:** real-inference tests pass when models are present; they are
  skipped (or use a fixture guard) when models are absent, so the skeleton tests
  remain runnable.
- **Verification:** `pytest backend/tests -q` passes with models present.

### EM4 — Tune thresholds on the validation split only

**User story:** As the reasoning engine, I want configurable confidence
thresholds for routing (e.g. "clarify" if confidence < threshold), so that
low-confidence predictions trigger a safe fallback.

- The `config/thresholds.yaml` file SHALL define a `clarify` threshold (e.g.
  0.65) and a version string (e.g. `thresholds-0.1.0`).
- The threshold value SHALL be chosen by inspecting the validation-split
  confidence distribution (from the training notebook or a separate tuning
  script). It SHALL NOT be tuned on the frozen test split.
- The reasoning engine (`backend/app/reasoning/`) SHALL read the threshold and
  log the `threshold_version` in the analysis provenance (alongside
  `model_version`, `lexicon_version`, etc.) for reproducibility.
- **Acceptance:** `config/thresholds.yaml` exists with a `clarify` entry and a
  version; the reasoning decision logs `threshold_version`.
- **Verification:** `pytest backend/tests/test_reasoning.py -q` passes;
  provenance includes `threshold_version`.

### EM5 — Per-language evaluation reports

**User story:** As an evaluator, I want written evaluation reports per language,
so that model performance is documented and auditable.

- Two markdown files SHALL be written: `docs/eval_reports/emotion_en.md` and
  `docs/eval_reports/emotion_roman_ur.md`.
- Each report SHALL include (per language):
  - Test-set sample size `n`.
  - Accuracy with Wilson 95% CI.
  - Macro-F1 with bootstrap 95% CI.
  - Per-class F1 for all 5 labels.
  - Frozen test-set sha256 (so the numbers are tied to the exact data).
  - Model version, backbone name, and library versions used (from
    `ml/export/requirements_used.json`).
  - Known limitations (e.g. `en` `fear_anxiety` is under-represented; `roman_ur`
    spelling variation).
- The reports SHALL state "Metrics are per language; never pooled."
- **Acceptance:** both `.md` files exist and match the notebook output.
- **Verification:** the reports exist and a diff against the notebook's printed
  eval results shows consistency.

---

## Notes

- **Architecture decision (locked):** per-language models (one for `en`, one for
  `roman_ur`). This is reversible by owner request, but the notebook and backend
  wiring assume this choice. Pooling the two languages into one multilingual
  model would need the notebook rewritten.
- **Data contract** (read `ml/data/prepare_datasets.py` for full detail):
  - JSONL rows: `text, label, language, source, split` (train/val/test).
  - `label` is one of: `joy, sadness, fear_anxiety, anger, neutral`.
  - Frozen test files: `emotion_en.test.FROZEN.jsonl`,
    `emotion_roman_ur.test.FROZEN.jsonl`.
  - `en` uses original GoEmotions splits; `roman_ur` uses a deterministic hash
    split (80/10/10). `en` is heavily imbalanced (`fear_anxiety` ~541 train);
    `roman_ur` is balanced (~3000/class train).
- **Backend ONNX contract** (read `backend/app/emotion/classifier.py`):
  - `LABELS = (joy, sadness, fear_anxiety, anger, neutral)` — output logits
    must be in this order.
  - Inference uses `CPUExecutionProvider` only.
  - Expects files at `ml/export/emotion_{lang}_int8.onnx` and
    `ml/export/{lang}_tokenizer/`.
