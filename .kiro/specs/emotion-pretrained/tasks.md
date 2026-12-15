# Implementation Plan: Emotion Model via Pre-trained Models (Phase 1)

## Overview

Replace the never-run training plan with verified pre-trained models. One task per run; each ends with raw command output; the owner verifies before the next task. Read `requirements.md` in this folder first. Tests must never call the network or an LLM: in PowerShell, `$env:OPENROUTER_API_KEY=""` deletes the variable and `backend/.env` then supplies a real key, so block it in-process (`os.environ['OPENROUTER_API_KEY']=''`) for any manual Python check; pytest's conftest already blocks it.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 1, "tasks": ["1"] },
    { "id": 2, "tasks": ["2"] },
    { "id": 3, "tasks": ["3"] },
    { "id": 4, "tasks": ["4"] },
    { "id": 5, "tasks": ["5"] },
    { "id": 6, "tasks": ["6"] }
  ]
}
```

## Tasks

- [x] 1. English model: fetch, verify, declare dependencies
  - Add `mindmate/ml/models/fetch_models.py` (standard library only) that downloads from `https://huggingface.co/SamLowe/roberta-base-go_emotions-onnx/resolve/90ee0c1c4796d370e68968687b8ba51fc11224f4/<file>` the files `onnx/model_quantized.onnx`, `onnx/tokenizer.json`, `onnx/config.json` into `mindmate/ml/export/en/`, skips files already present, and writes `mindmate/ml/export/en/SHA256SUMS.txt` plus `mindmate/ml/models/en_manifest.json` (repo id, revision, license MIT, file names, sizes, sha256, label order from `config.json` `id2label`). Make sure `mindmate/ml/export/en/` binaries stay gitignored; commit only the manifest.
  - Add pinned dependencies with one-line reasons in a new `mindmate/docs/decisions/0002-emotion-inference-deps.md`: `onnxruntime` (CPU build) and `tokenizers` (fast tokenizer from `tokenizer.json`, no PyTorch). Put them in a `ml` optional extra in `backend/pyproject.toml`, confirm the exact versions exist on PyPI for the venv's Python version, then install them into `mindmate/backend/.venv` only. Do not install transformers, torch or CUDA.
  - Add `mindmate/ml/models/check_model.py`: load the int8 model with `CPUExecutionProvider`, tokenize two sample sentences with `tokenizers`, run, and print input names, output shape, number of labels (must be 28), and the label order.
  - Verification: run `fetch_models.py` (network: Hugging Face only), `check_model.py`, full backend `pytest -q -p no:cacheprovider`, `ruff check --no-cache .`, and `git status --short` showing no `.onnx` file staged or tracked.
  - Requirements: EP1

- [x] 2. English evaluation on the frozen test split
  - Add `mindmate/ml/eval/emotion_eval.py` (CPU, batch inference with `onnxruntime` + `tokenizers`): sigmoid over 28 logits; core score = max sigmoid over the fine labels in each core group (Ekman grouping from `ml/data/raw/goemotions/ekman_mapping.json` and `ml/data/label_maps.yaml`; `neutral` from the `neutral` label; disgust/surprise groups excluded); convert the 5 core scores to log-odds and fit one temperature on the English **validation** split by NLL over the softmax of those 5 scores (document this choice); evaluate on `emotion_en.test.FROZEN.jsonl` (verify its sha256 against `stats.json` first).
  - Report: n, accuracy with Wilson 95% CI, macro-F1 with bootstrap 95% CI (1000 resamples, seed 42), per-class precision/recall/F1/support, confusion matrix, ECE (15 equal-width bins) before and after temperature, NLL, Brier, latency p50/p95 per message on this CPU. Write `mindmate/docs/eval_reports/emotion_en.md` and `mindmate/ml/export/en/calibration.json` (temperature, aggregation method, label order, model revision). Never print or store message text in reports.
  - Verification: the run's raw output; the report file; backend tests and ruff still green.
  - Requirements: EP2

- [x] 3. Backend English inference wiring
  - Update `backend/app/emotion/classifier.py`: per-language model registry pointing at `ml/export/<lang>/`; `tokenizers` instead of `transformers`; English path applies sigmoid, Ekman aggregation and the calibrated temperature from `calibration.json`, and returns the calibrated 5-core distribution plus the top fine labels (`EmotionPrediction` gains `fine_scores`/`fine_labels`, backward compatible). Missing files or packages still raise `ModelNotAvailable`; Roman Urdu stays unavailable until task 5.
  - Make the classifier long-lived: one instance created once (module-level lazy singleton or FastAPI app state) and injected into `respond`, so the ONNX session is not rebuilt per request.
  - Tests: unit tests with synthetic logits for aggregation and temperature; a real-inference test that skips cleanly when `ml/export/en/` or `onnxruntime` is absent; a test that two calls reuse one session.
  - Verification: full backend suite, ruff, and one in-process English sample through `respond` with the LLM gateway set to None (no network) showing emotion, confidence and strategy.
  - Requirements: EP3

- [ ] 4. Roman Urdu conversion notebook (owner runs it in Colab)
  - Read `modeling_emotion.py` and `config.json` of `Inferencelab/roman-urdu-emotion-xlmr-v2` at revision `6edee71a6596b8e65de1eecca936c2b6da9675b1` and summarise what the custom head does before writing any code (no code execution from the repo on the laptop).
  - Create `mindmate/ml/notebooks/roman_urdu_onnx_export.ipynb` for Colab: pinned installs, load at the pinned revision with `trust_remote_code=True`, export logits-only ONNX (opset 17, dynamic batch and sequence), dynamic int8 quantization, parity check (argmax agreement and max logit difference on 200 validation rows), file size, and a zip with `model_int8.onnx`, `tokenizer.json`, `config.json`, `SHA256SUMS.txt`. Validate the notebook JSON with the standard library (no installs).
  - Verification: notebook structure check output; instructions for the owner.
  - Requirements: EP4

- [ ] 5. Roman Urdu wiring and evaluation
  - After the owner places the Colab output in `mindmate/ml/export/roman_ur/`: verify checksums, add the Roman Urdu path to the classifier (softmax over 7, map to 5 core, temperature fitted on the Roman Urdu validation split), extend `emotion_eval.py`, and write `docs/eval_reports/emotion_roman_ur.md` clearly marked "in-distribution (test set overlaps the model's training corpus), not a generalisation estimate". If `mindmate/ml/data/independent/roman_ur.jsonl` exists, evaluate it separately.
  - Requirements: EP5

- [ ] 6. Clarify threshold per language (validation only)
  - Compute coverage and selective-accuracy curves on each language's validation split; pick the smallest threshold whose lower 95% Wilson bound on selective accuracy reaches the owner's target (default placeholder 0.70, to be confirmed); support per-language thresholds in `config/thresholds.yaml` and the reasoning engine; record the chosen values and curves in the eval reports.
  - Requirements: EP6