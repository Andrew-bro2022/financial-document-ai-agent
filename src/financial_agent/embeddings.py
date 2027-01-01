"""Versioned local MiniLM inference and PostgreSQL embedding cache."""

from hashlib import sha256

from .models import ROOT

MODEL_ID = "Xenova/all-MiniLM-L6-v2"
MODEL_REVISION = "751bff37182d3f1213fa05d7196b954e230abad9"
MODEL_DIMENSIONS = 384
MODEL_KEY = f"{MODEL_ID}@{MODEL_REVISION}:onnx-quantized-mean-l2-256-v1:{MODEL_DIMENSIONS}"
CACHE = ROOT / ".cache/huggingface/hub"


class ModelUnavailable(RuntimeError):
    pass


class MiniLM:
    def __init__(self, *, allow_download: bool = False):
        try:
            import numpy as np
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ModelUnavailable("Install the optional vector dependencies.") from exc

        def locate(filename):
            return hf_hub_download(
                MODEL_ID,
                filename,
                revision=MODEL_REVISION,
                cache_dir=CACHE,
                local_files_only=not allow_download,
                etag_timeout=10,
            )

        try:
            self.tokenizer = Tokenizer.from_file(locate("tokenizer.json"))
            self.tokenizer.enable_truncation(max_length=256)
            self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            self.session = ort.InferenceSession(
                locate("onnx/model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
            )
        except Exception as exc:
            raise ModelUnavailable(
                "MiniLM could not be loaded. Use --download-model to populate the model cache."
            ) from exc
        self.np = np

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        np = self.np
        batch = self.tokenizer.encode_batch(texts)
        mask = np.array([entry.attention_mask for entry in batch], dtype=np.int64)
        inputs = {
            "input_ids": np.array([entry.ids for entry in batch], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.array([entry.type_ids for entry in batch], dtype=np.int64),
        }
        tokens = self.session.run(["last_hidden_state"], inputs)[0]
        pooled = (tokens * mask[..., None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        if (
            pooled.shape[1] != MODEL_DIMENSIONS
            or not np.isfinite(pooled).all()
            or (norms == 0).any()
        ):
            raise ModelUnavailable("MiniLM returned invalid embeddings.")
        return (pooled / norms).tolist()


def index_active_evidence(conn, model: MiniLM, corpus: str = "demo") -> dict:
    """Reuse cached encodings across evidence IDs and report versions."""
    with conn.transaction():
        rows = conn.execute(
            """
            SELECT e.id, e.body
            FROM evidence e JOIN sources s ON s.active_document_id = e.document_id
            WHERE s.corpus = %s AND NOT EXISTS (
                SELECT FROM evidence_embeddings link
                WHERE link.evidence_id = e.id AND link.model_key = %s
            )
            ORDER BY e.id
            """,
            (corpus, MODEL_KEY),
        ).fetchall()
        by_hash = {sha256(row["body"].encode()).hexdigest(): row["body"] for row in rows}
        existing = {
            item["content_hash"]
            for item in conn.execute(
                "SELECT content_hash FROM embeddings WHERE model_key = %s "
                "AND content_hash = ANY(%s)",
                (MODEL_KEY, list(by_hash)),
            )
        }
        pending = [key for key in by_hash if key not in existing]
        with conn.cursor() as cursor:
            for start in range(0, len(pending), 32):
                batch = pending[start : start + 32]
                vectors = model.encode([by_hash[key] for key in batch])
                cursor.executemany(
                    "INSERT INTO embeddings VALUES (%s, %s, %s::vector) ON CONFLICT DO NOTHING",
                    [
                        (MODEL_KEY, key, str(vector))
                        for key, vector in zip(batch, vectors, strict=True)
                    ],
                )
            cursor.executemany(
                "INSERT INTO evidence_embeddings VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                [(row["id"], MODEL_KEY, sha256(row["body"].encode()).hexdigest()) for row in rows],
            )
    return {"model_key": MODEL_KEY, "encoded": len(pending), "linked": len(rows)}
