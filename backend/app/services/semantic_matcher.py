import hashlib
import logging
import re
from collections import OrderedDict
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Product, ProductEmbedding
from app.services.nlp_parser import normalize_text

logger = logging.getLogger(__name__)

_TOKEN_DIM = 512
_ONNX_SESSION = None
_ONNX_TOKENIZER = None
_ONNX_INIT_ATTEMPTED = False
_BATCH_SIZE = 32
_MAX_IN_MEMORY_CANDIDATES = 2048
_CATALOG_CACHE: OrderedDict[Tuple[int, str], Tuple[List[int], Dict[int, str], np.ndarray]] = OrderedDict()
_LEGACY_CACHE: OrderedDict[Tuple[int, str], Tuple[List[int], np.ndarray]] = OrderedDict()
_CACHE_LOCK = Lock()
_EMBEDDER_LOCK = Lock()
_TOKENIZER_LOCK = Lock()
_INFERENCE_SEMAPHORE = BoundedSemaphore(max(1, int(getattr(settings, "AI_MAX_CONCURRENT_JOBS", 2))))


def _onnx_model_version() -> str:
    return f"onnx:{settings.SEMANTIC_MODEL_REPO}:v1"


def _trigram_model_version() -> str:
    return "trigram-hash:v1"


def _load_onnx_embedder():
    with _EMBEDDER_LOCK:
        return _initialize_onnx_embedder()


def _initialize_onnx_embedder():
    """
    Lazily load quantized multilingual MiniLM ONNX model + tokenizer into CPU RAM
    with bounded intra/inter-op threads and dynamic padding.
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
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL

        sess = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        tok = Tokenizer.from_file(tok_path)
        tok.enable_truncation(max_length=128)
        # Dynamic padding avoids wasting FLOPs padding short queries to 128 tokens
        tok.enable_padding(pad_id=0, pad_token="[PAD]")
        _ONNX_SESSION = sess
        _ONNX_TOKENIZER = tok
        logger.info("Loaded bounded ONNX semantic model: %s", settings.SEMANTIC_MODEL_REPO)
    except Exception as exc:
        logger.warning("ONNX semantic model unavailable (%s); using offline trigram fallback.", type(exc).__name__)
    return _ONNX_SESSION, _ONNX_TOKENIZER


def get_semantic_model_version() -> str:
    sess, tok = _load_onnx_embedder()
    if sess is not None and tok is not None:
        return _onnx_model_version()
    return _trigram_model_version()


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


def _embed_texts_with_version(texts: List[str], batch_size: int = _BATCH_SIZE) -> Tuple[np.ndarray, str]:
    """Encode strings in bounded batches and return (vectors, active_model_version)."""
    if not texts:
        return np.zeros((0, _TOKEN_DIM), dtype=np.float32), get_semantic_model_version()
    sess, tok = _load_onnx_embedder()
    if sess is not None and tok is not None:
        try:
            input_names = {i.name for i in sess.get_inputs()}
            batches = []
            step = max(1, min(batch_size, _BATCH_SIZE))
            with _INFERENCE_SEMAPHORE:
                for start in range(0, len(texts), step):
                    chunk = [normalize_text(t or "") for t in texts[start : start + step]]
                    with _TOKENIZER_LOCK:
                        encodings = tok.encode_batch(chunk)
                    input_ids = np.array([e.ids for e in encodings], dtype=np.int64)
                    attention_mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
                    feed: Dict[str, Any] = {"input_ids": input_ids, "attention_mask": attention_mask}
                    if "token_type_ids" in input_names:
                        feed["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)
                    outputs = sess.run(None, feed)[0]  # (B, L, H)
                    mask_expanded = np.expand_dims(attention_mask, axis=-1).astype(np.float32)
                    pooled = (outputs * mask_expanded).sum(axis=1) / np.clip(mask_expanded.sum(axis=1), 1e-9, None)
                    norms = np.linalg.norm(pooled, axis=1, keepdims=True)
                    norms = np.where(norms == 0, 1.0, norms)
                    batches.append((pooled / norms).astype(np.float32))
            return np.concatenate(batches, axis=0), _onnx_model_version()
        except Exception as exc:
            logger.warning("ONNX inference failed (%s); falling back to trigram vector.", type(exc).__name__)
    return _phonetic_trigram_embed(texts), _trigram_model_version()


def embed_texts(texts: List[str], batch_size: int = _BATCH_SIZE) -> np.ndarray:
    """Encode strings into L2-normalized semantic vectors using bounded ONNX MiniLM or offline fallback."""
    vectors, _ = _embed_texts_with_version(texts, batch_size=batch_size)
    return vectors


def _product_semantic_text(p: Any) -> str:
    watt = f"{p.wattage}W {p.wattage} watt" if getattr(p, "wattage", None) else ""
    return f"{p.brand} {p.category} {p.model_name} {watt} {p.color_cct or ''} {p.sku} {p.aliases or ''}"


def _product_text_digest(p: Any) -> Tuple[str, str]:
    text = _product_semantic_text(p)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text, digest


def invalidate_catalog_cache(distributor_id: Optional[int] = None) -> None:
    with _CACHE_LOCK:
        if distributor_id is None:
            _CATALOG_CACHE.clear()
            _LEGACY_CACHE.clear()
            return
        for key in [k for k in _CATALOG_CACHE if k[0] == distributor_id]:
            _CATALOG_CACHE.pop(key, None)
        for key in [k for k in _LEGACY_CACHE if k[0] == distributor_id]:
            _LEGACY_CACHE.pop(key, None)


def _fetch_existing_embeddings_map(
    db: Session,
    distributor_id: int,
    model_version: str,
    product_ids: Optional[List[int]] = None,
) -> Dict[int, ProductEmbedding]:
    if product_ids is None:
        rows = (
            db.query(ProductEmbedding)
            .filter(
                ProductEmbedding.distributor_id == distributor_id,
                ProductEmbedding.model_version == model_version,
            )
            .order_by(ProductEmbedding.product_id)
            .all()
        )
        return {r.product_id: r for r in rows}

    found: Dict[int, ProductEmbedding] = {}
    for start in range(0, len(product_ids), 500):
        chunk = product_ids[start : start + 500]
        rows = (
            db.query(ProductEmbedding)
            .filter(
                ProductEmbedding.distributor_id == distributor_id,
                ProductEmbedding.model_version == model_version,
                ProductEmbedding.product_id.in_(chunk),
            )
            .all()
        )
        for r in rows:
            found[r.product_id] = r
    return found


def sync_catalog_embeddings(
    db: Session,
    distributor_id: int,
    product_ids: Optional[List[int]] = None,
    batch_size: int = _BATCH_SIZE,
    max_sync: Optional[int] = None,
    products_override: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """
    Persistently index new or modified product texts into product_embeddings
    for the active model version without re-encoding unchanged SKUs.
    """
    model_version = get_semantic_model_version()
    if products_override is not None:
        active_products = list(products_override)
    else:
        q = db.query(Product).filter(
            Product.distributor_id == distributor_id,
            Product.is_active == True,
        )
        if product_ids:
            # Query in safe bind-param slices when called incrementally with explicit IDs
            if len(product_ids) <= 500:
                active_products = q.filter(Product.id.in_(product_ids)).order_by(Product.id).all()
            else:
                active_products = q.order_by(Product.id).all()
                id_set = set(product_ids)
                active_products = [p for p in active_products if p.id in id_set]
        else:
            active_products = q.order_by(Product.id).all()

    target_ids = [p.id for p in active_products] if product_ids is not None else None
    existing_map = _fetch_existing_embeddings_map(db, distributor_id, model_version, target_ids)

    pending: List[Tuple[Any, str, str]] = []
    unchanged = 0
    for prod in active_products:
        text, digest = _product_text_digest(prod)
        rec = existing_map.get(prod.id)
        if rec is not None and rec.text_digest == digest and rec.vector_blob:
            unchanged += 1
        else:
            pending.append((prod, text, digest))

    if max_sync is not None and max_sync >= 0:
        pending = pending[:max_sync]

    indexed = 0
    effective_batch = max(1, min(batch_size, _BATCH_SIZE))
    actual_version = model_version
    for start in range(0, len(pending), effective_batch):
        chunk = pending[start : start + effective_batch]
        vectors, actual_version = _embed_texts_with_version([item[1] for item in chunk], batch_size=effective_batch)
        if actual_version != model_version:
            existing_map = _fetch_existing_embeddings_map(db, distributor_id, actual_version, target_ids)
            model_version = actual_version

        for row_idx, (prod, _text, digest) in enumerate(chunk):
            vec = np.asarray(vectors[row_idx], dtype=np.float32)
            blob = vec.tobytes()
            dim = int(vec.shape[0])
            rec = existing_map.get(prod.id)
            if rec is None:
                rec = ProductEmbedding(
                    distributor_id=distributor_id,
                    product_id=prod.id,
                    model_version=model_version,
                    text_digest=digest,
                    embedding_dim=dim,
                    vector_blob=blob,
                )
                db.add(rec)
                existing_map[prod.id] = rec
            else:
                rec.text_digest = digest
                rec.embedding_dim = dim
                rec.vector_blob = blob
            indexed += 1

        if (start // effective_batch + 1) % 32 == 0:
            db.flush()

    deleted = 0
    if product_ids is None and max_sync is None and products_override is None:
        active_id_set = {p.id for p in active_products}
        stale_ids = [pid for pid in existing_map.keys() if pid not in active_id_set]
        for start in range(0, len(stale_ids), 500):
            deleted += (
                db.query(ProductEmbedding)
                .filter(
                    ProductEmbedding.distributor_id == distributor_id,
                    ProductEmbedding.model_version == model_version,
                    ProductEmbedding.product_id.in_(stale_ids[start : start + 500]),
                )
                .delete(synchronize_session=False)
            )

    if indexed > 0 or deleted > 0:
        db.commit()
        invalidate_catalog_cache(distributor_id)

    return {
        "model_version": model_version,
        "indexed": indexed,
        "unchanged": unchanged,
        "deleted": deleted,
        "total_active": len(active_products),
    }


def _load_or_build_persistent_matrix(
    db: Session,
    distributor_id: int,
    products: List[Any],
    model_version: str,
) -> Optional[Tuple[List[int], np.ndarray]]:
    prod_ids = [p.id for p in products]
    expected_digests = {p.id: _product_text_digest(p)[1] for p in products}

    with _CACHE_LOCK:
        cached = _CATALOG_CACHE.get((distributor_id, model_version))
        if cached is not None:
            _CATALOG_CACHE.move_to_end((distributor_id, model_version))
            c_ids, c_digests, c_mat = cached
            if len(c_ids) == len(prod_ids) and c_ids == prod_ids and all(
                c_digests.get(pid) == expected_digests[pid] for pid in prod_ids
            ):
                return c_ids, c_mat

    sync_catalog_embeddings(
        db,
        distributor_id,
        product_ids=prod_ids if len(prod_ids) <= _MAX_IN_MEMORY_CANDIDATES else None,
        products_override=products,
    )
    active_version = get_semantic_model_version()
    rows_map = _fetch_existing_embeddings_map(
        db,
        distributor_id,
        active_version,
        prod_ids if len(prod_ids) <= 500 else None,
    )
    ordered_ids: List[int] = []
    vectors: List[np.ndarray] = []
    digest_map: Dict[int, str] = {}
    expected_dim: Optional[int] = None
    for pid in prod_ids:
        rec = rows_map.get(pid)
        if rec is None or not rec.vector_blob:
            continue
        vec = np.frombuffer(rec.vector_blob, dtype=np.float32)
        if expected_dim is None:
            expected_dim = int(vec.shape[0])
        if vec.shape[0] != expected_dim:
            continue
        ordered_ids.append(pid)
        vectors.append(vec)
        digest_map[pid] = rec.text_digest

    if not vectors:
        return None

    mat = np.vstack(vectors).astype(np.float32, copy=False)
    with _CACHE_LOCK:
        _CATALOG_CACHE[(distributor_id, active_version)] = (ordered_ids, digest_map, mat)
        if len(_CATALOG_CACHE) > 16:
            _CATALOG_CACHE.popitem(last=False)
    return ordered_ids, mat


def rank_products_from_persistent_index(
    db: Session,
    distributor_id: int,
    query_text: str,
    top_k: int = 5,
) -> List[Tuple[float, Product]]:
    """
    Search all indexed catalog products for a tenant cleanly using stored ProductEmbedding
    rows without full-catalogue re-encoding per request.
    """
    if not (query_text or "").strip():
        return []
    model_version = get_semantic_model_version()
    q_vecs, actual_version = _embed_texts_with_version([query_text], batch_size=1)
    if len(q_vecs) == 0:
        return []
    q_vec = q_vecs[0]

    with _CACHE_LOCK:
        cached = _CATALOG_CACHE.get((distributor_id, actual_version))
        if cached is not None:
            _CATALOG_CACHE.move_to_end((distributor_id, actual_version))
            ids, _digests, mat = cached
        else:
            ids = None
            mat = None

    if ids is None or mat is None or mat.shape[1] != len(q_vec):
        rows = (
            db.query(
                ProductEmbedding.product_id,
                ProductEmbedding.text_digest,
                ProductEmbedding.embedding_dim,
                ProductEmbedding.vector_blob,
            )
            .filter(
                ProductEmbedding.distributor_id == distributor_id,
                ProductEmbedding.model_version == actual_version,
            )
            .order_by(ProductEmbedding.product_id)
            .all()
        )
        if not rows:
            return []
        target_dim = len(q_vec)
        ids = []
        digests: Dict[int, str] = {}
        vecs: List[np.ndarray] = []
        for pid, digest, dim, blob in rows:
            if dim != target_dim or not blob:
                continue
            ids.append(pid)
            digests[pid] = digest
            vecs.append(np.frombuffer(blob, dtype=np.float32))
        if not vecs:
            return []
        mat = np.vstack(vecs).astype(np.float32, copy=False)
        with _CACHE_LOCK:
            _CATALOG_CACHE[(distributor_id, actual_version)] = (ids, digests, mat)
            if len(_CATALOG_CACHE) > 16:
                _CATALOG_CACHE.popitem(last=False)

    sims = mat @ q_vec
    k = min(top_k, len(ids))
    if k <= 0:
        return []
    # Argpartition avoids full O(N log N) sort over 50k+ rows
    top_idx = np.argpartition(-sims, k - 1)[:k] if k < len(ids) else np.arange(len(ids))
    top_idx = top_idx[np.argsort(-sims[top_idx])]
    top_pids = [ids[int(i)] for i in top_idx]
    prod_map = {
        p.id: p
        for p in db.query(Product)
        .filter(Product.distributor_id == distributor_id, Product.is_active == True, Product.id.in_(top_pids))
        .all()
    }
    return [
        (float(sims[int(i)]), prod_map[ids[int(i)]])
        for i in top_idx
        if ids[int(i)] in prod_map
    ]


def rank_products_semantically(
    distributor_id: int,
    query_text: str,
    products: List[Any],
    top_k: int = 5,
    db: Optional[Session] = None,
) -> List[Tuple[float, Any]]:
    """
    Score candidate products by cosine similarity against normalized Hinglish/English query.
    Uses persistent versioned embeddings when `db` is supplied, falling back cleanly
    to bounded LRU cache in standalone calls.
    """
    if not products or not (query_text or "").strip():
        return []

    prod_by_id = {p.id: p for p in products}

    if db is not None:
        q_vecs, active_version = _embed_texts_with_version([query_text], batch_size=1)
        q_vec = q_vecs[0]
        built = _load_or_build_persistent_matrix(db, distributor_id, products, active_version)
        if built is not None:
            ids, mat = built
            if mat.shape[1] == len(q_vec):
                sims = mat @ q_vec
                k = min(top_k, len(ids))
                top_idx = np.argpartition(-sims, k - 1)[:k] if k < len(ids) else np.arange(len(ids))
                top_idx = top_idx[np.argsort(-sims[top_idx])]
                return [
                    (float(sims[int(idx)]), prod_by_id[ids[int(idx)]])
                    for idx in top_idx
                    if ids[int(idx)] in prod_by_id
                ]

    if len(products) > _MAX_IN_MEMORY_CANDIDATES:
        return []

    sig_src = "|".join(f"{p.id}:{_product_semantic_text(p)}" for p in products)
    catalog_digest = hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:16]
    cache_key = (distributor_id, catalog_digest)

    with _CACHE_LOCK:
        cached = _LEGACY_CACHE.get(cache_key)
        if cached is not None:
            _LEGACY_CACHE.move_to_end(cache_key)

    texts = [_product_semantic_text(p) for p in products]
    if cached is None:
        ids = [p.id for p in products]
        vectors, _ = _embed_texts_with_version([*texts, query_text])
        mat, q_vec = vectors[:-1], vectors[-1]
        with _CACHE_LOCK:
            _LEGACY_CACHE[cache_key] = (ids, mat)
            if len(_LEGACY_CACHE) > 32:
                _LEGACY_CACHE.popitem(last=False)
    else:
        ids, mat = cached
        q_vec = embed_texts([query_text])[0]
        if mat.shape[1] != len(q_vec):
            vectors = _phonetic_trigram_embed([*texts, query_text])
            ids = [p.id for p in products]
            mat, q_vec = vectors[:-1], vectors[-1]

    sims = mat @ q_vec
    k = min(top_k, len(ids))
    top_idx = np.argpartition(-sims, k - 1)[:k] if k < len(ids) else np.arange(len(ids))
    top_idx = top_idx[np.argsort(-sims[top_idx])]
    return [
        (float(sims[int(idx)]), prod_by_id[ids[int(idx)]])
        for idx in top_idx
        if ids[int(idx)] in prod_by_id
    ]
