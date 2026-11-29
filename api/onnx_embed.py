"""ONNX embeddings for the RAG node: the same code locally and in the cloud.

multilingual-e5-small in int8 ONNX (~120 MB) fits the Render free tier
(512 MB RAM) where the fp32 sentence-transformers build does not. Prod
document vectors are produced by this very module locally (export-prod
script), so question vectors served here stay model-consistent.
E5 requires prefixes: "query: " for questions, "passage: " for texts.
"""
import os
import pathlib

os.environ.setdefault(
    "HF_HOME",
    str(pathlib.Path(__file__).resolve().parent / "model-cache"),
)
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

ONNX_REPO = "xenova/multilingual-e5-small"
EMBED_MODEL = "intfloat/multilingual-e5-small (onnx int8)"
DIM = 384

_session = None
_tokenizer = None


def _get():
    global _session, _tokenizer
    if _session is None:
        from huggingface_hub import hf_hub_download
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_path = hf_hub_download(ONNX_REPO, "onnx/model_quantized.onnx")
        tok_path = hf_hub_download(ONNX_REPO, "tokenizer.json")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1  # 0.1 CPU on the free tier anyway
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False  # stay inside the 512 MB container
        _session = ort.InferenceSession(
            model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        _tokenizer = Tokenizer.from_file(tok_path)
        _tokenizer.enable_truncation(max_length=512)
    return _session, _tokenizer


def embed_texts(texts, is_query=False, batch_size=16):
    """Return one normalized embedding vector per text (e5-prefixed)."""
    import numpy as np

    prefix = "query: " if is_query else "passage: "
    session, tokenizer = _get()
    input_names = {i.name for i in session.get_inputs()}
    out = []
    for start in range(0, len(texts), batch_size):
        batch = [prefix + t for t in texts[start:start + batch_size]]
        encoded = tokenizer.encode_batch(batch)
        width = max(len(e.ids) for e in encoded)
        ids = np.zeros((len(encoded), width), dtype=np.int64)
        mask = np.zeros((len(encoded), width), dtype=np.int64)
        for i, e in enumerate(encoded):
            n = len(e.ids)
            ids[i, :n] = e.ids
            mask[i, :n] = e.attention_mask
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in input_names:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = session.run(None, feed)[0]  # (batch, seq, hidden)
        mask_f = mask[:, :, None].astype(np.float32)
        mean = (hidden * mask_f).sum(axis=1) / np.clip(mask_f.sum(axis=1), 1e-9, None)
        norm = np.clip(np.linalg.norm(mean, axis=1, keepdims=True), 1e-9, None)
        out.extend(mean / norm)
    return out
