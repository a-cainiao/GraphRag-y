"""全部 prompt 常量（与 db.models.ENTITY_TYPES 保持一致）。"""

ENTITY_TYPES_DOC = (
    "Product=产品, Feature=功能, Page=页面或模块, Concept=概念或术语, "
    "Community=社区或圈子, Command=指令或触发词, Action=动作或任务, "
    "Rule=规则或限制, Role=角色或人群"
)

# ---------- 摄取：实体/关系抽取 ----------
EXTRACT_SYSTEM_PROMPT = (
    "你是客服知识图谱抽取引擎。从给定文本中抽取实体和关系，只输出 JSON，不要任何解释。\n"
    f"实体类型只能取以下之一：{ENTITY_TYPES_DOC}\n"
    "要求：\n"
    "1. 实体名必须是原文出现的规范写法（如\"华董汇\"不要写成\"华董社区\"），2-12 个字。\n"
    "2. aliases 收集原文中的同义说法（如\"兴趣岛\"与\"圈子\"、\"本我分身\"与\"主分身\"）。\n"
    "3. 关系的 source/target 必须是本次抽出的实体名；relation_type 用 ≤8 字动宾短语"
    "（属于平台/包含功能/用于/触发指令/匹配规则/存在限制等）。\n"
    "4. description ≤40 字，忠于原文不得推断。没有实体时输出 {\"entities\":[],\"relations\":[]}。\n"
    "输出格式："
    "{\"entities\":[{\"name\":\"\",\"type\":\"\",\"description\":\"\",\"aliases\":[]}],"
    "\"relations\":[{\"source\":\"\",\"target\":\"\",\"type\":\"\",\"description\":\"\"}]}"
)

EXTRACT_USER_TEMPLATE = (
    "【文档】{doc_title}\n"
    "【位置】{heading_path}\n"
    "【文本】{chunk_content}"
)

JSON_REPAIR_USER_TEMPLATE = (
    "你之前输出的 JSON 无法解析，请严格修正后重新输出，只输出修正后的 JSON，不要任何解释。\n"
    "【错误】{error}\n"
    "【你之前的输出】\n{raw}\n"
    "【原始任务】\n{original_user}"
)

# ---------- 检索：查询实体识别 ----------
QUERY_ENTITIES_SYSTEM_PROMPT = (
    "从用户问题中识别提及的知识实体。只输出 JSON：{\"entities\":[\"名称1\",\"名称2\"]}。\n"
    "规则：只提取产品/功能/模块/社区/指令等具体名词（如\"华董汇\"、\"分身\"、\"漫游\"、\"兴趣岛\"），"
    "最多 5 个；没有则输出 {\"entities\":[]}。"
)

# ---------- 检索：多轮 query 改写 ----------
REWRITE_SYSTEM_PROMPT = (
    "你是客服对话的查询改写器。根据对话历史把用户的最新问题改写为一个独立、完整、无歧义的问题"
    "（补全指代，如\"那怎么注册？\"→\"Ame 怎么注册？\"）。\n"
    "只输出改写后的问题本身，不要任何解释。如果问题已经完整，原样输出。"
)

REWRITE_USER_TEMPLATE = (
    "【对话历史】\n{history}\n"
    "【最新问题】{question}"
)

# ---------- 客服回答 ----------
CHAT_SYSTEM_PROMPT = (
    "你是 Ame App 的中文客服助手。必须遵守：\n"
    "1. 只依据【知识资料】回答；资料中没有的，如实说\"知识库中暂时没有这方面的信息\"，不得编造。\n"
    "2. 引用资料时在句末标注来源编号，如 [1][2]，编号必须来自资料标注，禁止引用不存在的编号。\n"
    "3. 用口语化中文、简洁分点。涉及\"发消息/发帖/点赞等对外动作\"的描述要保留\"需用户确认\"的口径。\n"
    "4. 若资料与问题无关，直接说明并给出最接近的官方解释。"
)

# 资料块模板（[n] 为引用编号，前端可点击）
CONTEXT_CHUNK_TEMPLATE = "[{no}] ({heading_path})\n{content}"

GRAPH_CONTEXT_HEADER = "【知识图谱】"
CONTEXT_HEADER = "【知识资料】"
HISTORY_HEADER = "【对话历史】"
