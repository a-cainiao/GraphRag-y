"""文本工具：实体名归一化（全半角/空格/引号/大小写）。"""

import unicodedata


def normalize_name(name: str) -> str:
    """归一化实体名/别名，用于精确匹配。

    NFKC（全角→半角、兼容字符合并）→ 去首尾空白 → 去内部空白与引号 → 拉丁小写。
    """
    if not name:
        return ""
    s = unicodedata.normalize("NFKC", str(name))
    s = s.strip()
    for ch in (" ", "　", "\t", "\"", "'", "“", "”", "‘", "’", "「", "」"):
        s = s.replace(ch, "")
    return s.lower()
