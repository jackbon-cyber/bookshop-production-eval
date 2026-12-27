# -*- coding: utf-8 -*-
"""向量库：默认 Chroma 持久化后端，保留自研轻量库（numpy + JSON）作为离线降级。

由 `settings.VECTOR_BACKEND` 选择（`chroma` | `json`），Chroma 不可用时自动回落 `json`。
两种后端对外接口完全一致：upsert / delete / clear / count / stats / search / search_text / save，
调用方（api/book.py、api/dashboard.py、api/agentops.py、agent/tools.py）无需感知后端差异。

一本书 = 一个文档（标题 + 作者 + 分类 + 标签 + 简介）。
"""
import json
import logging
import os
import threading
from typing import List, Optional

import numpy as np

import settings
from agent import embedding

logger = logging.getLogger("bookshop.vector")

DIM_TAG = "dim"


def book_doc(book) -> str:
    """一本书拼成一个可检索文档"""
    parts = [
        book.get("title") if isinstance(book, dict) else book.title,
        book.get("author") if isinstance(book, dict) else book.author,
        book.get("category") if isinstance(book, dict) else book.category,
    ]
    tags = book.get("tags") if isinstance(book, dict) else book.tags
    desc = book.get("description") if isinstance(book, dict) else book.description
    if tags:
        parts.append(str(tags).replace(",", " ").replace("，", " "))
    if desc:
        parts.append(str(desc)[:220])
    return " | ".join([p for p in parts if p])


class VectorStore:
    backend = "json"

    def __init__(self, path: str):
        self.path = path
        self.dim = settings.EMBED_DIM
        self.engine = ""
        self.docs = {}  # doc_id -> {"text","meta","vec"}
        self._matrix: Optional[np.ndarray] = None
        self._ids: List[str] = []
        self._lock = threading.RLock()
        self._load()

    # ------------------------------------------------------------- 持久化
    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self.dim = int(raw.get(DIM_TAG) or self.dim)
            self.engine = raw.get("engine") or ""
            for item in raw.get("docs", []):
                self.docs[str(item["id"])] = {
                    "text": item.get("text", ""),
                    "meta": item.get("meta", {}),
                    "vec": item.get("vec", []),
                }
            self._invalidate()
            logger.info("vector store loaded: %s docs, dim=%s", len(self.docs), self.dim)
        except Exception as exc:
            logger.warning("vector store load failed: %s", exc)

    def save(self):
        with self._lock:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            payload = {
                DIM_TAG: self.dim,
                "engine": self.engine,
                "updatedAt": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "docs": [
                    {
                        "id": doc_id,
                        "text": item["text"],
                        "meta": item["meta"],
                        "vec": [round(float(v), 6) for v in item["vec"]],
                    }
                    for doc_id, item in self.docs.items()
                ],
            }
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, self.path)

    # ------------------------------------------------------------- 矩阵
    def _invalidate(self):
        self._matrix = None

    def _mat(self) -> np.ndarray:
        with self._lock:
            if self._matrix is None:
                self._ids = list(self.docs.keys())
                if not self._ids:
                    self._matrix = np.zeros((0, self.dim), dtype=np.float32)
                else:
                    rows = []
                    for doc_id in self._ids:
                        vec = self.docs[doc_id]["vec"]
                        if len(vec) != self.dim:
                            self.dim = len(vec) or self.dim
                        padded = list(vec) + [0.0] * max(0, self.dim - len(vec))
                        rows.append(padded[: self.dim])
                    self._matrix = np.asarray(rows, dtype=np.float32)
                    norms = np.linalg.norm(self._matrix, axis=1, keepdims=True)
                    norms[norms == 0] = 1.0
                    self._matrix = self._matrix / norms
            return self._matrix

    # ------------------------------------------------------------- CRUD
    def upsert(self, doc_id: str, text: str, meta: dict = None, vector: List[float] = None):
        with self._lock:
            vec = vector if vector is not None else embedding.hash_vector(text)
            if self.docs and len(vec) != self.dim and self.dim:
                raise ValueError(f"embedding dim mismatch: {len(vec)} vs store {self.dim}")
            self.dim = len(vec) or self.dim
            self.docs[str(doc_id)] = {"text": text, "meta": meta or {}, "vec": list(vec)}
            self.engine = embedding.engine()
            self._invalidate()

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            existed = self.docs.pop(str(doc_id), None) is not None
            if existed:
                self._invalidate()
            return existed

    def clear(self):
        with self._lock:
            self.docs.clear()
            self._invalidate()

    def count(self) -> int:
        return len(self.docs)

    def stats(self) -> dict:
        return {
            "docs": self.count(),
            "dim": self.dim,
            "engine": self.engine or embedding.engine(),
            "path": os.path.relpath(self.path, settings.BASE_DIR).replace("\\", "/"),
            "persisted": os.path.exists(self.path),
            "backend": self.backend,
        }

    # ------------------------------------------------------------- 检索
    def search(self, vector: List[float], top_k: int = 6, filter_meta: dict = None) -> List[dict]:
        matrix = self._mat()
        if matrix.shape[0] == 0:
            return []
        query = np.asarray(vector, dtype=np.float32)
        if query.shape[0] != matrix.shape[1]:
            logger.warning("query dim %s != store dim %s", query.shape[0], matrix.shape[1])
            return []
        norm = float(np.linalg.norm(query))
        if norm > 0:
            query = query / norm
        scores = matrix @ query
        order = np.argsort(-scores)[: max(1, top_k * 3)]
        results = []
        for idx in order:
            doc_id = self._ids[int(idx)]
            item = self.docs.get(doc_id) or {}
            meta = item.get("meta") or {}
            if filter_meta:
                if any(str(meta.get(k, "")) != str(v) for k, v in filter_meta.items() if v not in (None, "")):
                    continue
            results.append(
                {"id": doc_id, "score": float(scores[int(idx)]), "text": item.get("text", ""), "meta": meta}
            )
            if len(results) >= top_k:
                break
        return results

    def search_text(self, query: str, top_k: int = 6, filter_meta: dict = None) -> List[dict]:
        vec = embedding.hash_vector(query, self.dim)
        return self.search(vec, top_k, filter_meta)


_store = None  # ChromaStore | VectorStore，由 settings.VECTOR_BACKEND 决定


def _sanitize_meta(meta: dict) -> dict:
    """Chroma metadata 仅接受 str/int/float/bool：None 丢弃，容器类型转字符串"""
    out = {}
    for key, value in (meta or {}).items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            out[key] = value
        else:
            out[key] = str(value)
    return out


class ChromaStore:
    """Chroma 持久化向量库（cosine 距离 → 检索时换算回余弦相似度）"""

    backend = "chroma"

    def __init__(self, path: str, collection: str = "books"):
        import chromadb

        self.path = path
        self.collection_name = collection
        self.dim = settings.EMBED_DIM
        self.engine = ""
        self._lock = threading.RLock()
        self._client = chromadb.PersistentClient(path=path)
        self._col = self._client.get_or_create_collection(
            name=collection, metadata={"hnsw:space": "cosine"}
        )
        self.engine = str((self._col.metadata or {}).get("embedEngine") or "")
        self.dim = self._probe_dim() or self.dim
        logger.info(
            "chroma store loaded: %s docs, dim=%s, collection=%s",
            self.count(), self.dim, collection,
        )

    # ------------------------------------------------------------- 维度 / 元信息
    def _probe_dim(self) -> int:
        """从已有向量反推维度（集合内第一个文档）"""
        with self._lock:
            try:
                got = self._col.get(limit=1, include=["embeddings"])
            except Exception:
                return 0
        vecs = got.get("embeddings")
        shape = getattr(vecs, "shape", None)
        if shape and len(shape) > 1:
            return int(shape[1])
        if isinstance(vecs, (list, tuple)) and len(vecs) and hasattr(vecs[0], "__len__"):
            return len(vecs[0])
        return 0

    def _remember_engine(self):
        with self._lock:
            try:
                self._col.modify(metadata={
                    "hnsw:space": "cosine",
                    "embedEngine": self.engine or embedding.engine(),
                    "embedDim": self.dim,
                })
            except Exception as exc:  # 元信息仅用于展示，失败不影响检索
                logger.debug("chroma modify metadata failed: %s", exc)

    # ------------------------------------------------------------- 持久化（Chroma 写入即落盘）
    def save(self):
        with self._lock:
            self._remember_engine()

    # ------------------------------------------------------------- CRUD
    def upsert(self, doc_id: str, text: str, meta: dict = None, vector: List[float] = None):
        with self._lock:
            vec = list(vector) if vector is not None else embedding.hash_vector(text, self.dim)
            if self.count() and self.dim and len(vec) != self.dim:
                raise ValueError(f"embedding dim mismatch: {len(vec)} vs store {self.dim}")
            self.dim = len(vec) or self.dim
            self.engine = embedding.engine()
            self._col.upsert(
                ids=[str(doc_id)],
                embeddings=[vec],
                documents=[text or ""],
                metadatas=[_sanitize_meta(meta)],
            )
            self._remember_engine()

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            try:
                existed = bool((self._col.get(ids=[str(doc_id)]) or {}).get("ids"))
            except Exception:
                existed = False
            if existed:
                self._col.delete(ids=[str(doc_id)])
            return existed

    def clear(self):
        with self._lock:
            try:
                self._client.delete_collection(self.collection_name)
            except Exception as exc:
                logger.debug("chroma delete_collection failed: %s", exc)
            self._col = self._client.get_or_create_collection(
                name=self.collection_name, metadata={"hnsw:space": "cosine"}
            )

    def count(self) -> int:
        try:
            return int(self._col.count())
        except Exception as exc:
            logger.warning("chroma count failed: %s", exc)
            return 0

    def stats(self) -> dict:
        return {
            "docs": self.count(),
            "dim": self.dim,
            "engine": self.engine or embedding.engine(),
            "path": "%s#%s" % (
                os.path.relpath(self.path, settings.BASE_DIR).replace("\\", "/"),
                self.collection_name,
            ),
            "persisted": os.path.exists(os.path.join(self.path, "chroma.sqlite3")),
            "backend": self.backend,
        }

    # ------------------------------------------------------------- 检索
    def search(self, vector: List[float], top_k: int = 6, filter_meta: dict = None) -> List[dict]:
        with self._lock:
            total = self.count()
            if total == 0:
                return []
            query = [float(v) for v in vector]
            if self.dim and len(query) != self.dim:
                logger.warning("query dim %s != store dim %s", len(query), self.dim)
                return []
            where = {
                key: value
                for key, value in (filter_meta or {}).items()
                if value not in (None, "")
            }
            try:
                res = self._col.query(
                    query_embeddings=[query],
                    n_results=min(max(1, top_k), total),
                    where=where or None,
                    include=["metadatas", "documents", "distances"],
                )
            except Exception as exc:
                logger.warning("chroma query failed: %s", exc)
                return []
        ids = (res.get("ids") or [[]])[0]
        texts = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        results = []
        for idx, doc_id in enumerate(ids):
            meta = metas[idx] or {}
            # where 只做等值过滤，这里再校验一遍，保持与 JSON 后端一致的语义
            if filter_meta and any(
                str(meta.get(k, "")) != str(v) for k, v in filter_meta.items() if v not in (None, "")
            ):
                continue
            results.append({
                "id": doc_id,
                "score": 1.0 - float(dists[idx] or 0.0),  # cosine distance -> similarity
                "text": texts[idx] or "",
                "meta": meta,
            })
            if len(results) >= max(1, top_k):
                break
        return results

    def search_text(self, query: str, top_k: int = 6, filter_meta: dict = None) -> List[dict]:
        """纯本地哈希向量检索（与远端模型建的索引不同维时无意义，保留接口对齐）"""
        return self.search(embedding.hash_vector(query, self.dim), top_k, filter_meta)


def _build_store():
    backend = (settings.VECTOR_BACKEND or "json").strip().lower()
    if backend == "chroma":
        try:
            return ChromaStore(settings.CHROMA_DIR, settings.CHROMA_COLLECTION)
        except Exception as exc:
            logger.warning("chroma 不可用，回落自研 JSON 向量库：%s", exc)
    return VectorStore(settings.VECTOR_STORE_PATH)


def get_store():
    global _store
    if _store is None:
        _store = _build_store()
    return _store


async def embed_for_store(texts: List[str]) -> List[List[float]]:
    """按当前 store 维度决定是否走远端：本地库存在且维度与远端不一致时强制本地"""
    store = get_store()
    if store.count() and store.engine and store.engine.startswith("local"):
        return embedding.hash_embed_texts(texts)
    return await embedding.embed_texts(texts)


async def index_book(book) -> bool:
    from models import Book

    if isinstance(book, int):
        book = await Book.filter(id=book).first()
    if not book:
        return False
    store = get_store()
    text = book_doc(book)
    vectors = await embed_for_store([text])
    meta = {
        "bookId": book.id,
        "title": book.title,
        "author": book.author,
        "category": book.category,
        "tags": book.tags,
        "rating": book.rating,
        "pages": book.pages,
    }
    try:
        store.upsert(f"book:{book.id}", text, meta, vectors[0])
        store.save()
        return True
    except ValueError as exc:  # 维度不一致：重建索引
        logger.warning("reindex triggered: %s", exc)
        await reindex_all()
        return True


async def remove_book(book_id: int) -> bool:
    store = get_store()
    removed = store.delete(f"book:{book_id}")
    if removed:
        store.save()
    return removed


async def reindex_all() -> dict:
    """全量重建索引"""
    from models import Book

    store = get_store()
    books = await Book.all()
    texts = [book_doc(b) for b in books]
    vectors = await embedding.embed_texts(texts) if texts else []
    store.clear()
    for book, text, vector in zip(books, texts, vectors):
        store.upsert(
            f"book:{book.id}",
            text,
            {
                "bookId": book.id,
                "title": book.title,
                "author": book.author,
                "category": book.category,
                "tags": book.tags,
                "rating": book.rating,
                "pages": book.pages,
            },
            vector,
        )
    store.save()
    return {"indexed": store.count(), "total": len(books), **store.stats()}


async def search_books(query: str, top_k: int = None) -> List[dict]:
    store = get_store()
    if store.count() == 0:
        await reindex_all()
    vectors = await embed_for_store([query]) if store.count() else []
    if not vectors:
        return []
    return store.search(vectors[0], top_k or settings.RETRIEVE_TOP_K)


def is_empty() -> bool:
    return get_store().count() == 0
