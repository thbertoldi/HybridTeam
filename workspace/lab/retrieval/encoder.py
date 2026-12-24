"""CPU-only local retrieval encoder. No model loader, model code or remote API."""

import hashlib
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
FILES = {
    "model.onnx": "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}


class Encoder:
    def __init__(self, folder: Path):
        start = time.perf_counter()
        for file, checksum in FILES.items():
            with (folder / file).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != checksum:
                    raise ValueError(f"Unexpected E5 artifact: {file}")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_padding(
            pad_id=self.tokenizer.token_to_id("<pad>"), pad_token="<pad>"
        )
        self.tokenizer.enable_truncation(max_length=512)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        options.inter_op_num_threads = 1
        # Interleaved non-vector calls should not be charged for idle inference workers.
        for pool in ("intra_op", "inter_op"):
            options.add_session_config_entry(f"session.{pool}.allow_spinning", "0")
        self.model = ort.InferenceSession(
            str(folder / "model.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self.startup_ms = (time.perf_counter() - start) * 1000

    def encode(self, texts: list[str], *, query: bool) -> np.ndarray:
        prefix = "query: " if query else "passage: "
        results = []
        for offset in range(0, len(texts), 32):
            encoded = self.tokenizer.encode_batch(
                [prefix + t for t in texts[offset : offset + 32]]
            )
            ids = np.asarray([t.ids for t in encoded], dtype=np.int64)
            mask = np.asarray([t.attention_mask for t in encoded], dtype=np.int64)
            hidden = self.model.run(
                ["last_hidden_state"],
                {
                    "input_ids": ids,
                    "attention_mask": mask,
                    "token_type_ids": np.zeros_like(ids),
                },
            )[0]
            weights = mask[:, :, None].astype(np.float32)
            pooled = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
            results.append(pooled / np.linalg.norm(pooled, axis=1, keepdims=True))
        matrix = np.vstack(results)
        if matrix.shape != (len(texts), 384) or not np.isfinite(matrix).all():
            raise ValueError("Expected one finite, normalized vector per input.")
        return matrix


def literal(vector):
    return "[" + ",".join(map(str, vector.tolist())) + "]"
