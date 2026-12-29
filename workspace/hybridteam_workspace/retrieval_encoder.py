"""Pinned local embedding models or a project-operated BGE-M3 endpoint."""

import hashlib
import os
import re
from pathlib import Path

from .retrieval import ENV, post

BGE = "BAAI/bge-m3"
E5 = "intfloat/multilingual-e5-small"

# Pin the complete ONNX graph, its external data and the corresponding tokenizer.
MODELS = {
    BGE: ("5617a9f61b028005a4858fdac845db406aefb181", 1024, {
        "model.onnx": "f84251230831afb359ab26d9fd37d5936d4d9bb5d1d5410e66442f630f24435b",
        "model.onnx_data": "1eebfb28493f67bba03ce0ef64bfdc7fc5a3bd9d7493f818bb1d78cd798416b4",
        "tokenizer.json": "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790",
    }),
    E5: ("614241f622f53c4eeff9890bdc4f31cfecc418b3", 384, {
        "model.onnx": "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665",
        "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    }),
}


class LocalEncoder:
    """No remote loader. E5 uses masked means, the BGE export supplies the pooled sentence."""

    def __init__(self, folder: Path, name: str):
        self.name = name
        self.revision, self.dimensions, files = MODELS[name]
        for filename, expected in files.items():
            with (folder / filename).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("The local embedding artifacts do not match the pinned revision.")

        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("<pad>"), pad_token="<pad>")
        self.tokenizer.enable_truncation(max_length=512)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        options.inter_op_num_threads = 1
        for pool in ("intra_op", "inter_op"):
            options.add_session_config_entry(f"session.{pool}.allow_spinning", "0")
        self.model = ort.InferenceSession(str(folder / "model.onnx"), sess_options=options,
                                          providers=["CPUExecutionProvider"])
        self.output = "sentence_embedding" if name == BGE else "last_hidden_state"
        if self.output not in {output.name for output in self.model.get_outputs()}:
            raise ValueError("Unexpected embedding output.")

    def encode(self, texts, *, query):
        import numpy as np

        prefix = "" if self.name == BGE else ("query: " if query else "passage: ")
        encoded = self.tokenizer.encode_batch([prefix + text for text in texts])
        if any(item.overflowing for item in encoded):
            # Cover the entire input without allocating an unbounded attention matrix.
            # Re-encode each window with its own query/passage prefix and special tokens.
            if len(texts) > 1:
                return [self.encode([text], query=query)[0] for text in texts]
            text = texts[0]
            middle = len(text) // 2
            split = text.rfind(" ", middle // 2, middle + 1)
            split = split if split > 0 else middle
            if split == 0:
                raise ValueError("Invalid tokenizer context.")
            left, right = self.encode([text[:split], text[split:]], query=query)
            weight = split / len(text)
            return [[a * weight + b * (1 - weight) for a, b in zip(left, right, strict=True)]]
        ids = np.asarray([t.ids for t in encoded], dtype=np.int64)
        mask = np.asarray([t.attention_mask for t in encoded], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask}
        if self.name == E5:
            feeds["token_type_ids"] = np.zeros_like(ids)
        vectors = self.model.run([self.output], feeds)[0]
        if self.name == E5:
            weights = mask[:, :, None].astype(np.float32)
            vectors = (vectors * weights).sum(axis=1) / weights.sum(axis=1)
        return vectors.tolist()


class EmbeddingEndpoint:
    """The operator pins the served BGE-M3 deployment. Responses must identify the requested model."""

    dimensions = 1024

    def __init__(self, endpoint, token, name, revision):
        if (not endpoint.endswith("/v1/embeddings") or not re.fullmatch(r"[\w./:-]{1,160}", name, re.ASCII)
                or not re.fullmatch(r"[\w.:-]{1,160}", revision, re.ASCII)):
            raise ValueError("Specify the internal embedding endpoint and a pinned model revision.")
        self.endpoint, self.token = endpoint, token
        self.name, self.revision = name, revision

    def encode(self, texts, *, query):
        response = post(self.endpoint, self.token, {"input": texts, "model": self.name, "encoding_format": "float"},
                        timeout=10, max_response=2 * 1024 * 1024)
        records = response["data"]
        if (response["model"] != self.name or len(records) != len(texts)
                or any(type(item["index"]) is not int for item in records)
                or sorted(item["index"] for item in records) != list(range(len(texts)))):
            raise ValueError("Embedding response does not match the request.")
        return [item["embedding"] for item in sorted(records, key=lambda item: item["index"])]


def configured():
    endpoint = os.getenv(ENV + "EMBEDDINGS_URL")
    folder = os.getenv(ENV + "MODEL_DIR")
    if bool(folder) == bool(endpoint):
        raise ValueError("Select exactly one local model directory or internal embedding endpoint.")
    if endpoint:
        return EmbeddingEndpoint(endpoint, os.getenv(ENV + "EMBEDDINGS_TOKEN"),
                                 os.getenv(ENV + "MODEL", BGE), os.getenv(ENV + "MODEL_REVISION", ""))
    name = os.getenv(ENV + "MODEL", E5)
    if name not in MODELS or os.getenv(ENV + "MODEL_REVISION", MODELS[name][0]) != MODELS[name][0]:
        raise ValueError("Unrecognized local model revision.")
    return LocalEncoder(Path(folder), name)
