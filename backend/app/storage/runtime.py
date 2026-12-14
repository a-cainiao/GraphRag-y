"""进程级单例容器：图内存态与向量内存态。

lifespan 启动时 set_stores() 注入；服务层/路由层经 get_graph()/get_vector() 读取。
SQLite 是唯一持久真相：摄取事务提交后调用 graph_store.rebuild() 全量重载。
"""

from typing import Protocol

import numpy as np

from app.storage.graph_store import GraphStore


class VectorIndex(Protocol):
    """可替换的向量检索与更新接口，数据库适配器实现相同的调用约定。"""
    @property
    def count(self) -> int: ...

    def replace_many(self, removed_ids: list[int], vectors: dict[int, np.ndarray], *,
                     embedding_model: str | None = None) -> None: ...

    def remove(self, chunk_ids: list[int]) -> None: ...

    def search(self, query_vec: np.ndarray, top_k: int, weights: dict[int, float] | None = None) -> list[dict]: ...

_graph_store: GraphStore | None = None
_vector_store: VectorIndex | None = None


def set_stores(graph_store: GraphStore, vector_store: VectorIndex) -> None:
    global _graph_store, _vector_store
    _graph_store = graph_store
    _vector_store = vector_store


def get_graph() -> GraphStore:
    if _graph_store is None:
        raise RuntimeError("GraphStore 未初始化")
    return _graph_store


def get_vector() -> VectorIndex:
    if _vector_store is None:
        raise RuntimeError("VectorStore 未初始化")
    return _vector_store
