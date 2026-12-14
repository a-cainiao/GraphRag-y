"""向量内存态：numpy 矩阵余弦检索。

- 向量以 float32 BLOB 持久化在 chunks.embedding，已 L2 归一，余弦 = 点积
- 只加载 embedding_model 与当前配置一致的 chunk（模型/维度变更视为无向量）
"""

import numpy as np

from app.core.logging import get_logger
from app.db.models import Chunk

logger = get_logger(__name__)


class VectorStore:
    def __init__(self, dim: int, embedding_model: str = "") -> None:
        self._dim = dim
        self._embedding_model = embedding_model
        self._ids: list[int] = []          # 行号 -> chunk_id
        self._row_of: dict[int, int] = {}  # chunk_id -> 行号
        self._matrix = np.zeros((0, dim), dtype=np.float32)

    @property
    def count(self) -> int:
        return len(self._ids)

    # ---------- 加载 ----------
    def load(self, session_factory) -> None:
        db = session_factory()
        try:
            q = db.query(Chunk.id, Chunk.embedding).filter(Chunk.embedding.is_not(None))
            if self._embedding_model:
                q = q.filter(Chunk.embedding_model == self._embedding_model)
            ids: list[int] = []
            vecs: list[np.ndarray] = []
            for chunk_id, blob in q.all():
                vec = np.frombuffer(blob, dtype=np.float32)
                if vec.size != self._dim or not np.isfinite(vec).all():
                    continue
                ids.append(chunk_id)
                vecs.append(vec)
            self._ids = ids
            self._row_of = {cid: i for i, cid in enumerate(ids)}
            self._matrix = (
                np.vstack(vecs).astype(np.float32) if vecs else np.zeros((0, self._dim), dtype=np.float32)
            )
        finally:
            db.close()

    # ---------- 增删 ----------
    def replace_many(
        self, removed_ids: list[int], vectors: dict[int, np.ndarray], *, embedding_model: str | None = None,
    ) -> None:
        """一次替换整批向量。先校验再更新，保留未变动行的相对顺序。"""
        drop = set(removed_ids)
        if self._embedding_model and embedding_model is not None and embedding_model != self._embedding_model:
            # 与 load 规则一致，不能把同维度的其他模型向量混入检索。
            drop.update(vectors)
            vectors = {}
        checked = {}
        for cid, vector in vectors.items():
            vec = np.asarray(vector, dtype=np.float32).reshape(-1)
            if vec.size != self._dim or not np.isfinite(vec).all():
                raise ValueError(f"向量维度或数值异常，期望维度 {self._dim}")
            checked[cid] = vec

        drop.difference_update(checked)
        additions = [cid for cid in checked if cid not in self._row_of]
        if not additions and not any(cid in self._row_of for cid in drop):
            for cid, vec in checked.items():
                self._matrix[self._row_of[cid]] = vec
            return

        ids = [cid for cid in self._ids if cid not in drop]
        matrix = np.empty((len(ids) + len(additions), self._dim), dtype=np.float32)
        if len(ids) == self.count:
            matrix[:len(ids)] = self._matrix
        elif ids:
            matrix[:len(ids)] = self._matrix[[self._row_of[cid] for cid in ids]]
        ids.extend(additions)
        row_of = {cid: i for i, cid in enumerate(ids)}
        for cid, vec in checked.items():
            matrix[row_of[cid]] = vec
        self._ids, self._row_of, self._matrix = ids, row_of, matrix

    def add(self, chunk_id: int, vector: np.ndarray) -> None:
        self.replace_many([], {chunk_id: vector})

    def remove(self, chunk_ids: list[int]) -> None:
        self.replace_many(chunk_ids, {})

    # ---------- 检索 ----------
    def search(
        self,
        query_vec: np.ndarray,
        top_k: int,
        weights: dict[int, float] | None = None,
    ) -> list[dict]:
        """返回 [{chunk_id, cosine, score}]，score = cosine × weight，按 score 降序。"""
        if not self._ids:
            return []
        q = np.asarray(query_vec, dtype=np.float32).reshape(-1)
        if q.size != self._dim:
            raise ValueError(f"查询向量维度不符：期望 {self._dim}，实际 {q.size}")
        sims = self._matrix @ q  # 已归一，点积即余弦
        # 权重参与排序：score = cosine × weight，按 score 降序取 top_k
        if weights:
            w_vec = np.asarray(
                [float(weights.get(cid, 1.0)) for cid in self._ids], dtype=np.float32
            )
        else:
            w_vec = None
        scores = sims * w_vec if w_vec is not None else sims
        order = np.argsort(-scores)[: max(top_k, 0)]
        out: list[dict] = []
        for row in order:
            cid = self._ids[row]
            cosine = float(sims[row])
            weight = float(w_vec[row]) if w_vec is not None else 1.0
            out.append({"chunk_id": cid, "cosine": cosine, "score": cosine * weight})
        return out
