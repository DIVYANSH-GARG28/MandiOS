import hashlib
import logging
import re
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.core.config import settings
from app.services.nlp_parser import normalize_text

logger = logging.getLogger(__name__)

_TOKEN_DIM = 512
_ONNX_SESSION = None
_ONNX_TOKENIZER = None
_ONNX_INIT_ATTEMPTED = False
_BATCH_SIZE = 32
_MAX_SEMANTIC_CANDIDATES = 512
_CATALOG_CACHE: OrderedDict[Tuple[int, str], Tuple[List[int], np.ndarray]] = OrderedDict()
_CACHE_LOCK = Lock()
_EMBEDDER_LOCK = Lock()


def _load_onnx_embedder():
    with _EMBEDDER_LOCK:
        return _initialize_onnx_embedder()


def _initialize_onnx_embedder():
    """
    Lazily load quantized multilingual MiniLM ONNX model + tokenizer into CPU RAM.
    Disabled in APP_ENV=test and falls back seamlessly to local trigram embeddings if offline.
    """
    global _ONNX_SESSION, _ONNX_TOKENIZER, _ONNX_INIT_ATTEMPTED
    if _ONNX_INIT_ATTEMPTED:
        return _ONNX_SESSION, _ONNX_TOKENIZER
    _ONNX_INIT_ATTEMPTED = True

    if settings.APP_ENV == "test" or not settings.SEMANTIC_MODEL_ENABLED:
        return None, None

    try:
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer
        import onnxruntime as ort

        cache_dir = Path(settings.SEMANTIC_CACHE_DIR).expanduser()
        cache_dir.mkdir(parents=True, exist_ok=True)
        model_path = hf_hub_download(
            repo_id=settings.SEMANTIC_MODEL_REPO,
            filename="onnx/model_quantized.onnx",
            cache_dir=str(cache_dir),
        )
        tok_path = hf_hub_download(
            repo_id=settings.SEMANTIC_MODEL_REPO,
            filename="tokenizer.json",
            cache_dir=str(cache_dir),
        )
        sess = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        tok = Tokenizer.from_file(tok_path)
        tok.enable_truncation(max_length=128)
        tok.enable_padding(length=128)
        _ONNX_SESSION = sess
        _ONNX_TOKENIZER = tok
        logger.info("Loaded offline ONNX semantic model: %s", settings.SEMANTIC_MODEL_REPO)
    except Exception as exc:
        logger.warning("ONNX semantic model unavailable (%s); using offline trigram fallback.", type(exc).__name__)
    return _ONNX_SESSION, _ONNX_TOKENIZER


def _phonetic_trigram_embed(texts: List[str]) -> np.ndarray:
    """Fast zero-network deterministic character/word n-gram cosine vector in pure NumPy."""
    mat = np.zeros((len(texts), _TOKEN_DIM), dtype=np.float32)
    for idx, raw in enumerate(texts):
        norm = normalize_text(raw or "")
        clean = re.sub(r"[^a-z0-9\s]", " ", norm)
        tokens = [t for t in clean.split() if t]
        features: List[str] = []
        for tok in tokens:
            features.append(f"w:{tok}")
            padded = f"^{tok}$"
            for i in range(max(1, len(padded) - 2)):
                features.append(padded[i : i + 3])
        if not features:
            continue
        for feat in features:
            bucket = int.from_bytes(hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest(), "little") % _TOKEN_DIM
            mat[idx, bucket] += 1.0
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return mat / norms


def embed_texts(texts: List[str]) -> np.ndarray:
    """Encode strings into L2-normalized semantic vectors using ONNX MiniLM or offline fallback."""
    if not texts:
        return np.zeros((0, _TOKEN_DIM), dtype=np.float32)
    sess, tok = _load_onnx_embedder()
    if sess is not None and tok is not None:
        try:
            batches = []
            for start in range(0, len(texts), _BATCH_SIZE):
                encodings = tok.encode_batch([normalize_text(t or "") for t in texts[start : start + _BATCH_SIZE]])
                input_ids = np.array([e.ids for e in encodings], dtype=np.int64)
                attention_mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
                feed: Dict[str, Any] = {"input_ids": input_ids, "attention_mask": attention_mask}
                input_names = {i.name for i in sess.get_inputs()}
                if "token_type_ids" in input_names:
                    feed["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)
                outputs = sess.run(None, feed)[0]  # (B, L, H)
                mask_expanded = np.expand_dims(attention_mask, axis=-1).astype(np.float32)
                pooled = (outputs * mask_expanded).sum(axis=1) / np.clip(mask_expanded.sum(axis=1), 1e-9, None)
                norms = np.linalg.norm(pooled, axis=1, keepdims=True)
                norms = np.where(norms == 0, 1.0, norms)
                batches.append((pooled / norms).astype(np.float32))
            return np.concatenate(batches, axis=0)
        except Exception as exc:
            logger.warning("ONNX inference failed (%s); falling back to trigram vector.", type(exc).__name__)
    return _phonetic_trigram_embed(texts)


def _product_semantic_text(p: Any) -> str:
    watt = f"{p.wattage}W {p.wattage} watt" if getattr(p, "wattage", None) else ""
    return f"{p.brand} {p.category} {p.model_name} {watt} {p.color_cct or ''} {p.sku} {p.aliases or ''}"


def rank_products_semantically(
    distributor_id: int,
    query_text: str,
    products: List[Any],
    top_k: int = 5,
) -> List[Tuple[float, Any]]:
    """
    Score candidate products by cosine similarity against normalized Hinglish/English query.
    Caches product matrix per (distributor_id, catalog_digest) in RAM.
    """
    if not products or len(products) > _MAX_SEMANTIC_CANDIDATES or not (query_text or "").strip():
        return []

    sig_src = "|".join(f"{p.id}:{_product_semantic_text(p)}" for p in products)
    catalog_digest = hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:16]
    cache_key = (distributor_id, catalog_digest)

    with _CACHE_LOCK:
        cached = _CATALOG_CACHE.get(cache_key)
        if cached is not None:
            _CATALOG_CACHE.move_to_end(cache_key)
    prod_by_id = {p.id: p for p in products}
    texts = [_product_semantic_text(p) for p in products]
    if cached is None:
        ids = [p.id for p in products]
        vectors = embed_texts([*texts, query_text])
        mat, q_vec = vectors[:-1], vectors[-1]
        with _CACHE_LOCK:
            _CATALOG_CACHE[cache_key] = (ids, mat)
            if len(_CATALOG_CACHE) > 32:
                _CATALOG_CACHE.popitem(last=False)
    else:
        ids, mat = cached
        q_vec = embed_texts([query_text])[0]
        if mat.shape[1] != len(q_vec):
            # An inference fallback may change embedding dimensions.
            vectors = _phonetic_trigram_embed([*texts, query_text])
            ids = [p.id for p in products]
            mat, q_vec = vectors[:-1], vectors[-1]

    sims = mat @ q_vec
    order = np.argsort(-sims)[:top_k]

    results: List[Tuple[float, Any]] = []
    for idx in order:
        pid = ids[int(idx)]
        prod = prod_by_id.get(pid)
        if prod is not None:
            results.append((float(sims[int(idx)]), prod))
    return results
