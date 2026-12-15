"""Fetch the pinned English emotion ONNX model (standard library only).

Downloads from Hugging Face into ml/export/en/, skips files already present,
then writes SHA256SUMS.txt and ml/models/en_manifest.json.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

REPO_ID = "SamLowe/roberta-base-go_emotions-onnx"
REVISION = "90ee0c1c4796d370e68968687b8ba51fc11224f4"
LICENSE = "MIT"
BASE_URL = f"https://huggingface.co/{REPO_ID}/resolve/{REVISION}/"
REMOTE_FILES = [
    "onnx/model_quantized.onnx",
    "onnx/tokenizer.json",
    "onnx/config.json",
    "onnx/tokenizer_config.json",
    "onnx/special_tokens_map.json",
]

MODELS_DIR = Path(__file__).resolve().parent
ROOT = MODELS_DIR.parent  # mindmate/ml
EXPORT_DIR = ROOT / "export" / "en"
MANIFEST = MODELS_DIR / "en_manifest.json"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(remote: str, dest: Path) -> None:
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(BASE_URL + remote, timeout=60) as resp, part.open("wb") as out:
            while chunk := resp.read(1024 * 1024):
                out.write(chunk)
        if part.stat().st_size == 0:
            raise RuntimeError(f"downloaded file is empty: {remote}")
        part.replace(dest)
    finally:
        if part.exists():
            part.unlink()


def main() -> int:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    entries = []
    for remote in REMOTE_FILES:
        name = remote.rsplit("/", 1)[-1]
        dest = EXPORT_DIR / name
        if dest.exists() and dest.stat().st_size > 0:
            print(f"skip (present): {name}")
        else:
            print(f"download: {remote}")
            _download(remote, dest)
        entries.append(
            {
                "name": name,
                "remote_path": remote,
                "size_bytes": dest.stat().st_size,
                "sha256": _sha256(dest),
            }
        )

    sums = "".join(f"{e['sha256']}  {e['name']}\n" for e in entries)
    (EXPORT_DIR / "SHA256SUMS.txt").write_text(sums, encoding="utf-8", newline="\n")

    config = json.loads((EXPORT_DIR / "config.json").read_text(encoding="utf-8"))
    id2label = config["id2label"]
    labels = [id2label[str(i)] for i in range(len(id2label))]

    manifest = {
        "repo_id": REPO_ID,
        "revision": REVISION,
        "license": LICENSE,
        "source_url_template": BASE_URL + "<remote_path>",
        "quantization": "int8 (model_quantized.onnx)",
        "task": "multi-label; apply sigmoid per label, not softmax",
        "inputs": ["input_ids", "attention_mask"],
        "num_labels": len(labels),
        "labels": labels,
        "files": entries,
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {EXPORT_DIR / 'SHA256SUMS.txt'}")
    print(f"wrote {MANIFEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
