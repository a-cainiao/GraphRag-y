"""LLM 实体/关系抽取 + 输出校验。

校验规则（丢弃而非报错，保证摄取不中断）：
- 实体名非空且 ≤32 字；type 必须在 9 类体系内
- 同名同 type 去重（aliases 取并集）
- 关系两端必须能解析到本次保留的实体，否则丢关系
- relation_type 截断到 16 字
"""

from dataclasses import dataclass, field

from app.core.config import get_settings
from app.core.text import normalize_name
from app.db.models import ENTITY_TYPES
from app.llm import prompts
from app.llm.client import BaseLLMClient


@dataclass
class ExtractedEntity:
    name: str
    entity_type: str
    description: str = ""
    aliases: list[str] = field(default_factory=list)


@dataclass
class ExtractedRelation:
    source: str
    target: str
    relation_type: str
    description: str = ""


@dataclass
class ExtractionResult:
    entities: list[ExtractedEntity] = field(default_factory=list)
    relations: list[ExtractedRelation] = field(default_factory=list)


def validate_extraction(raw: dict) -> ExtractionResult:
    """对 LLM 输出做净化校验。"""
    result = ExtractionResult()

    kept: dict[tuple[str, str], ExtractedEntity] = {}  # (规范化名, 类型) -> 实体
    for item in raw.get("entities") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        etype = str(item.get("type") or "").strip()
        if not name or len(name) > 32:
            continue
        if etype not in ENTITY_TYPES:
            continue
        description = str(item.get("description") or "").strip()[:120]
        aliases_raw = item.get("aliases") or []
        aliases = []
        for a in aliases_raw if isinstance(aliases_raw, list) else []:
            a = str(a or "").strip()
            if a and len(a) <= 32 and normalize_name(a) != normalize_name(name):
                aliases.append(a)
        key = (normalize_name(name), etype)
        if key in kept:
            existing = kept[key]
            existing.description = max(existing.description, description, key=len)
            for a in aliases:
                if a not in existing.aliases:
                    existing.aliases.append(a)
        else:
            kept[key] = ExtractedEntity(
                name=name, entity_type=etype, description=description, aliases=aliases
            )
    result.entities = list(kept.values())

    names = {normalize_name(e.name) for e in result.entities}
    seen_rel: set[tuple[str, str, str]] = set()
    for item in raw.get("relations") or []:
        if not isinstance(item, dict):
            continue
        src = str(item.get("source") or "").strip()
        tgt = str(item.get("target") or "").strip()
        rel = str(item.get("type") or "").strip()[:16]
        if not (src and tgt and rel):
            continue
        if normalize_name(src) not in names or normalize_name(tgt) not in names:
            continue  # 悬空关系
        if normalize_name(src) == normalize_name(tgt):
            continue  # 自环关系
        key = (normalize_name(src), rel, normalize_name(tgt))
        if key in seen_rel:
            continue
        seen_rel.add(key)
        description = str(item.get("description") or "").strip()[:200]
        result.relations.append(
            ExtractedRelation(source=src, target=tgt, relation_type=rel, description=description)
        )
    return result


async def extract_chunk(
    llm: BaseLLMClient,
    doc_title: str,
    heading_path: str,
    chunk_content: str,
) -> ExtractionResult:
    """对单个 chunk 调 LLM 抽取（溯源精确到块）。解析异常向上抛出，由摄取层记录。"""
    settings = get_settings()
    raw = await llm.chat_json(
        prompts.EXTRACT_SYSTEM_PROMPT,
        prompts.EXTRACT_USER_TEMPLATE.format(
            doc_title=doc_title, heading_path=heading_path or "（无标题）", chunk_content=chunk_content
        ),
        model=settings.llm_extract_model,
        temperature=settings.llm_extract_temperature,
    )
    return validate_extraction(raw)
