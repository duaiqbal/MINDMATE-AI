# 0002. Emotion inference dependencies

- Status: Accepted
- Date: 2026-12-15

## Decision

Add an optional `ml` extra to `backend/pyproject.toml` with two pinned packages:

| Package | Version | Reason |
|---|---|---|
| `onnxruntime` | 1.32.0 | CPU build; runs the int8 ONNX emotion models. |
| `tokenizers` | 0.23.3 | Fast tokenizer loaded from `tokenizer.json`, no PyTorch needed. |

## How the versions were confirmed

- Both were the latest release listed by `pip index versions <package>` for the venv's Python (3.12.10).
- Windows cp312 wheels were downloadable with `pip download --no-deps --only-binary=:all:`.

## Not installed

`torch`, `transformers`, and any CUDA build. The dev machine is CPU-only and training happens in Colab/Kaggle.

## Transitive packages

pip pulled these unpinned transitive packages into the venv: numpy, flatbuffers, protobuf, huggingface-hub, hf-xet, httpx2, httpcore2, fsspec, tqdm, truststore. They are not pinned in `pyproject.toml`.

## Model binaries

Model files under `ml/export/<lang>/` are gitignored. Fetch them with `ml/models/fetch_models.py`; the committed `ml/models/en_manifest.json` records revision, sizes and sha256.
