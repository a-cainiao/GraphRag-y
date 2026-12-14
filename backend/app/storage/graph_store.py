"""图内存态：NetworkX MultiDiGraph。

SQLite 是唯一持久真相；本类只做内存操作层：
- load/rebuild：从库全量重建（库 <1MB，全量重载 <100ms，规避双写不一致）
- resolve_all：规范化名/别名 → 候选实体
- subgraph：BFS 多跳邻域（供检索与可视化）
"""

import networkx as nx

from app.core.logging import get_logger
from app.core.text import normalize_name
from app.db.models import Entity, Relation

logger = get_logger(__name__)


class GraphStore:
    def __init__(self) -> None:
        self._graph = nx.MultiDiGraph()
        self._candidates: dict[str, list[int]] = {}

    # ---------- 基本属性 ----------
    @property
    def graph(self) -> nx.MultiDiGraph:
        return self._graph

    @property
    def node_count(self) -> int:
        return self._graph.number_of_nodes()

    @property
    def edge_count(self) -> int:
        return self._graph.number_of_edges()

    @property
    def alias_map(self) -> dict[str, int]:
        """兼容旧调用方，仅返回无歧义的名称。"""
        return {k: ids[0] for k, ids in self._candidates.items() if len(ids) == 1}

    # ---------- 加载 ----------
    def load(self, session_factory) -> None:
        """从 SQLite 全量重建内存图。session_factory 为 sessionmaker 实例。"""
        db = session_factory()
        try:
            graph = nx.MultiDiGraph()
            candidates: dict[str, list[int]] = {}
            for e in db.query(Entity).order_by(Entity.mention_count.desc(), Entity.id):
                graph.add_node(
                    e.id,
                    name=e.name,
                    entity_type=e.entity_type,
                    description=e.description or "",
                    aliases=list(e.aliases or []),
                    mention_count=e.mention_count,
                    weight=e.weight,
                )
                for alias in [e.name, *(e.aliases or [])]:
                    key = normalize_name(alias)
                    if key and e.id not in candidates.setdefault(key, []):
                        candidates[key].append(e.id)
            for r in db.query(Relation).all():
                if r.source_entity_id in graph and r.target_entity_id in graph:
                    graph.add_edge(
                        r.source_entity_id,
                        r.target_entity_id,
                        key=f"{r.source_entity_id}:{r.relation_type}:{r.target_entity_id}",
                        relation_id=r.id,
                        relation_type=r.relation_type,
                        description=r.description or "",
                        evidence_count=r.evidence_count,
                    )
            self._graph = graph
            self._candidates = candidates
        finally:
            db.close()

    # 别名（避免与上方局部变量混淆的转发写法）
    rebuild = load

    # ---------- 查询 ----------
    def resolve(self, name: str) -> int | None:
        """同名异类或共享别名时，交由调用方使用 resolve_all 消歧。"""
        ids = self.resolve_all(name)
        return ids[0] if len(ids) == 1 else None

    def resolve_all(self, name: str) -> list[int]:
        return list(self._candidates.get(normalize_name(name), []))

    def has_entity(self, entity_id: int) -> bool:
        return entity_id in self._graph

    def node_info(self, entity_id: int) -> dict | None:
        if entity_id not in self._graph:
            return None
        attrs = dict(self._graph.nodes[entity_id])
        attrs["id"] = entity_id
        return attrs

    def all_entity_ids(self) -> list[int]:
        return list(self._graph.nodes)

    def fuzzy_candidates(self, name: str, entity_type: str) -> list[int]:
        """同类型且名称包含关系的候选（中文友好，供查询实体匹配用）。"""
        norm = normalize_name(name)
        if not norm:
            return []
        out: list[int] = []
        for nid, attrs in self._graph.nodes(data=True):
            if attrs.get("entity_type") != entity_type and entity_type != "*":
                continue
            candidate = normalize_name(attrs.get("name", ""))
            if norm in candidate or candidate in norm:
                out.append(nid)
        return out

    def neighbors(self, entity_id: int, limit: int) -> list[dict]:
        """一跳邻居（含出入边），按 evidence_count 降序截断。"""
        if entity_id not in self._graph:
            return []
        rows: list[dict] = []
        for src, tgt, key, data in self._graph.out_edges(entity_id, keys=True, data=True):
            rows.append({
                "direction": "out",
                "relation_id": data["relation_id"],
                "other_id": tgt,
                "relation_type": data.get("relation_type", ""),
                "description": data.get("description", ""),
                "evidence_count": data.get("evidence_count", 1),
                "edge_key": key,
            })
        for src, tgt, key, data in self._graph.in_edges(entity_id, keys=True, data=True):
            rows.append({
                "direction": "in",
                "relation_id": data["relation_id"],
                "other_id": src,
                "relation_type": data.get("relation_type", ""),
                "description": data.get("description", ""),
                "evidence_count": data.get("evidence_count", 1),
                "edge_key": key,
            })
        rows.sort(key=lambda r: r["evidence_count"], reverse=True)
        return rows[:limit]

    def subgraph(self, entity_ids: list[int], hops: int = 1, neighbor_limit: int = 15, max_nodes: int = 80) -> dict:
        """以 seed 实体为中心 BFS 扩展，返回 {nodes, edges}（含 seed）。"""
        frontier = list(dict.fromkeys(eid for eid in entity_ids if eid in self._graph))[:max_nodes]
        visited = dict.fromkeys(frontier)
        seen_edges = set()
        edges: list[dict] = []
        for _ in range(max(hops, 0)):
            nxt = []
            for eid in frontier:
                for row in self.neighbors(eid, neighbor_limit):
                    other = row["other_id"]
                    if row["relation_id"] in seen_edges:
                        continue
                    if other not in visited:
                        if len(visited) >= max_nodes:
                            continue
                        visited[other] = None
                        nxt.append(other)
                    seen_edges.add(row["relation_id"])
                    edges.append({
                        "relation_id": row["relation_id"],
                        "source": eid if row["direction"] == "out" else other,
                        "target": other if row["direction"] == "out" else eid,
                        "relation_type": row["relation_type"],
                        "description": row["description"],
                        "evidence_count": row["evidence_count"],
                    })
            frontier = nxt
            if not frontier:
                break

        nodes = [self.node_info(nid) for nid in visited]
        nodes = [n for n in nodes if n]
        return {"nodes": nodes, "edges": edges}
