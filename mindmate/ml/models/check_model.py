"""Smoke-check the English int8 ONNX emotion model (no app, LLM or .env)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

EXPORT_DIR = Path(__file__).resolve().parent.parent / "export" / "en"
SAMPLES = [
    "I am so happy today, everything went well!",
    "I feel really worried and I can't stop thinking about tomorrow.",
]
MAX_LEN = 512
EXPECTED_LABELS = 28


def _pad_token() -> str:
    for fname in ("tokenizer_config.json", "special_tokens_map.json"):
        p = EXPORT_DIR / fname
        if p.exists():
            tok = json.loads(p.read_text(encoding="utf-8")).get("pad_token")
            if isinstance(tok, dict):
                tok = tok.get("content")
            if tok:
                return tok
    return "<pad>"


def main() -> int:
    config = json.loads((EXPORT_DIR / "config.json").read_text(encoding="utf-8"))
    id2label = config["id2label"]
    labels = [id2label[str(i)] for i in range(len(id2label))]

    tok = Tokenizer.from_file(str(EXPORT_DIR / "tokenizer.json"))
    pad = _pad_token()
    pad_id = tok.token_to_id(pad)
    if pad_id is None:
        print(f"pad token {pad!r} not in vocab", file=sys.stderr)
        return 1
    tok.enable_truncation(max_length=MAX_LEN)
    tok.enable_padding(pad_id=pad_id, pad_token=pad)

    sess = ort.InferenceSession(
        str(EXPORT_DIR / "model_quantized.onnx"), providers=["CPUExecutionProvider"]
    )
    input_names = [i.name for i in sess.get_inputs()]
    print("providers:", sess.get_providers())
    print("input names:", input_names)

    encs = tok.encode_batch(SAMPLES)
    feed = {
        "input_ids": np.array([e.ids for e in encs], dtype=np.int64),
        "attention_mask": np.array([e.attention_mask for e in encs], dtype=np.int64),
    }
    feed = {k: v for k, v in feed.items() if k in input_names}
    logits = sess.run(None, feed)[0]
    print("output shape:", tuple(logits.shape))
    print("number of labels:", logits.shape[-1])
    print("label order:", labels)

    probs = 1.0 / (1.0 + np.exp(-logits))
    for i, p in enumerate(probs):
        j = int(np.argmax(p))
        print(f"sample {i}: top={labels[j]} sigmoid={p[j]:.3f}")

    if logits.shape[-1] != EXPECTED_LABELS or len(labels) != EXPECTED_LABELS:
        print(f"expected {EXPECTED_LABELS} labels", file=sys.stderr)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
