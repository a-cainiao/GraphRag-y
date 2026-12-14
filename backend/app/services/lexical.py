"""In-memory BM25 postings for Chinese bigrams and Latin terms."""
from collections import Counter, defaultdict
from math import log1p
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk

_PARTS = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+")
_BRIDGE = re.compile("怎么|如何|请问|什么是|是什么|有什么|能不能|是做什么|能做什么|什么|吗|呢|怎样|哪些|可以|帮我|的")


def terms(text: str) -> set[str]:
    return set(tokenize(_BRIDGE.sub(" ", text)))


def tokenize(text: str):
    for part in _PARTS.findall(unicodedata.normalize("NFKC", text).casefold()):
        if part.isascii():
            yield part
        else:
            for i in range(len(part) - 1):
                yield part[i:i + 2]


class Index:
    def __init__(self, db: Session):
        self.by_term = defaultdict(list)
        lengths = {}
        for cid, heading, content in db.execute(select(Chunk.id, Chunk.heading_path, Chunk.content)):
            counts = Counter(tokenize(content))
            counts.update(tokenize(heading.rsplit(">", 1)[-1]))
            lengths[cid] = sum(counts.values())
            for term, freq in counts.items():
                self.by_term[term].append((cid, freq))
        self.n = len(lengths)
        mean = max(1, sum(lengths.values()) / max(1, self.n))
        self.norm = {cid: 1.2 * (0.25 + 0.75 * length / mean) for cid, length in lengths.items()}

    def search(self, query: str, limit: int) -> dict[int, float]:
        scores = Counter()
        for term in sorted(terms(query)):
            postings = self.by_term.get(term, [])
            idf = log1p((self.n - len(postings) + .5) / (len(postings) + .5))
            for cid, freq in postings:
                scores[cid] += idf * freq * 2.2 / (freq + self.norm[cid])
        return dict(scores.most_common(limit))


_index: Index | None = None


def invalidate():
    global _index
    _index = None


def search(db: Session, query: str, limit: int) -> dict[int, float]:
    global _index
    if _index is None:
        _index = Index(db)
    return _index.search(query, limit)
