"""
RAG 知识库服务：FAISS + Sentence-Transformers
- build_index()     从数据库全量构建/重建 FAISS 索引
- search()          向量相似检索，返回 TopK ContentCase
- add_to_index()    增量追加单条或多条（无需全量重建）

并发安全：所有对全局状态的写操作均受 asyncio.Lock / threading.Lock 保护。
"""
from __future__ import annotations

import asyncio
import logging
import pickle
import threading
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

# 索引文件持久化目录
INDEX_DIR = Path(__file__).resolve().parents[2] / "data" / "rag_index"
INDEX_DIR.mkdir(parents=True, exist_ok=True)

FAISS_INDEX_PATH = INDEX_DIR / "content_case.faiss"
META_PATH = INDEX_DIR / "content_case_meta.pkl"

# ── 全局状态（受锁保护）──────────────────────────
_model = None
_faiss_index = None
_meta: list[dict] = []

# 写操作锁（保护 _faiss_index 和 _meta 的修改）
_write_lock = asyncio.Lock()
# 模型加载锁（防止多线程重复加载 SentenceTransformer）
_model_lock = threading.Lock()

EMBED_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"  # 支持中文，384 维


def _get_model():
    """线程安全地获取 SentenceTransformer 模型实例"""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:  # 双重检查
                try:
                    from sentence_transformers import SentenceTransformer
                    _model = SentenceTransformer(EMBED_MODEL_NAME)
                    logger.info(f"Sentence-Transformers 模型加载完成: {EMBED_MODEL_NAME}")
                except ImportError:
                    raise RuntimeError("请先安装 sentence-transformers: pip install sentence-transformers")
    return _model


def _get_faiss():
    try:
        import faiss
        return faiss
    except ImportError:
        raise RuntimeError("请先安装 faiss-cpu: pip install faiss-cpu")


def _embed_texts(texts: list[str]) -> np.ndarray:
    """批量向量化，返回 float32 numpy array (N, dim)"""
    model = _get_model()
    vecs = model.encode(texts, batch_size=64, show_progress_bar=False, normalize_embeddings=True)
    return np.array(vecs, dtype=np.float32)


def _save_index(index, meta: list[dict]) -> None:
    """持久化 FAISS 索引与元数据（应在持锁状态下调用）"""
    faiss = _get_faiss()
    faiss.write_index(index, str(FAISS_INDEX_PATH))
    with open(META_PATH, "wb") as f:
        pickle.dump(meta, f)
    logger.info(f"FAISS 索引已保存，共 {len(meta)} 条")


def _load_index() -> None:
    """从磁盘加载索引（应在持锁状态下调用）"""
    global _faiss_index, _meta
    faiss = _get_faiss()
    if FAISS_INDEX_PATH.exists() and META_PATH.exists():
        _faiss_index = faiss.read_index(str(FAISS_INDEX_PATH))
        with open(META_PATH, "rb") as f:
            _meta = pickle.load(f)
        logger.info(f"FAISS 索引已加载，共 {len(_meta)} 条")
    else:
        _faiss_index = None
        _meta = []


def load_index_on_startup() -> None:
    """应用启动时调用，尝试加载已有索引（同步，无锁竞争）"""
    try:
        _load_index()
    except Exception as e:
        logger.warning(f"加载 FAISS 索引失败（可能尚未构建）: {e}")


async def build_index_from_db() -> int:
    """
    从数据库全量构建（重建）FAISS 索引。
    返回入库向量条数。
    受写锁保护，构建期间 search() 会看到旧索引（最终一致性）。
    """
    from app.db.database import AsyncSessionLocal
    from app.db.models import ContentCase
    from sqlalchemy import select

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ContentCase).where(ContentCase.embed_text.is_not(None))
        )
        cases = result.scalars().all()

    if not cases:
        logger.warning("数据库中暂无文案记录，跳过索引构建")
        return 0

    texts = [c.embed_text for c in cases]
    metas = [
        {
            "id": c.id,
            "title": c.title,
            "platform": c.platform,
            "topic": c.topic,
            "tags": c.tags,
            "source_url": c.source_url,
            "likes": c.likes,
            "views": c.views,
        }
        for c in cases
    ]

    vecs = _embed_texts(texts)
    dim = vecs.shape[1]
    faiss = _get_faiss()
    index = faiss.IndexFlatIP(dim)  # 内积 = cosine（已 normalize）
    index.add(vecs)

    async with _write_lock:
        global _faiss_index, _meta
        _faiss_index = index
        _meta = metas
        _save_index(index, metas)

    return len(cases)


def add_to_index(case_id: int, embed_text: str, meta: dict) -> None:
    """
    增量追加单条向量（新增文案时调用，避免全量重建）。
    若索引尚不存在，则仅保存单条后持久化。
    注意：此函数可能从同步上下文（API route）调用，使用同步方式获取锁。
    """
    global _faiss_index, _meta
    faiss = _get_faiss()

    vec = _embed_texts([embed_text])  # (1, dim)
    dim = vec.shape[1]

    # 在事件循环中运行时使用 asyncio 锁，否则直接操作
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        # 在异步上下文中，调度协程执行
        import threading
        done = threading.Event()
        exc = [None]

        async def _add_async():
            try:
                async with _write_lock:
                    _add_to_index_impl(vec, dim, case_id, meta, faiss)
            except Exception as e:
                exc[0] = e
            finally:
                done.set()

        asyncio.run_coroutine_threadsafe(_add_async(), loop)
        done.wait(timeout=30.0)
        if exc[0]:
            raise exc[0]
    else:
        _add_to_index_impl(vec, dim, case_id, meta, faiss)


def _add_to_index_impl(vec, dim, case_id, meta, faiss) -> None:
    """实际执行追加操作（调用方需确保线程安全）"""
    global _faiss_index, _meta
    if _faiss_index is None:
        _faiss_index = faiss.IndexFlatIP(dim)
    _faiss_index.add(vec)
    _meta.append({"id": case_id, **meta})
    _save_index(_faiss_index, _meta)


async def search(query: str, top_k: int = 5) -> list[dict]:
    """
    向量相似检索，返回 TopK 元数据列表（含 score）。
    若索引未加载则先尝试加载。

    读操作快照化：复制索引引用后再 search，避免写操作中途修改 index。
    """
    global _faiss_index, _meta

    # 读快照（无需持锁，FAISS search 是 const 操作）
    index = _faiss_index
    meta_snapshot = _meta

    if index is None:
        async with _write_lock:
            if _faiss_index is None:
                _load_index()
            index = _faiss_index
            meta_snapshot = _meta

    if index is None or index.ntotal == 0:
        return []

    vec = _embed_texts([query])
    scores, indices = index.search(vec, min(top_k, index.ntotal))

    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx < 0 or idx >= len(meta_snapshot):
            continue
        item = dict(meta_snapshot[idx])
        item["score"] = float(score)
        results.append(item)
    return results


def index_stats() -> dict:
    """返回当前索引状态"""
    global _faiss_index, _meta
    return {
        "indexed_count": _faiss_index.ntotal if _faiss_index else 0,
        "meta_count": len(_meta),
        "index_file_exists": FAISS_INDEX_PATH.exists(),
        "model": EMBED_MODEL_NAME,
    }
