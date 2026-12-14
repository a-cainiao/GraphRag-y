"""Reproducible, offline retrieval benchmark against the shipped knowledge base."""
import argparse
import asyncio
import logging
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

CASES = (
    ("如何在华董汇发布资源？", "发布资源"),
    ("怎么查看匹配资源？", "匹配资源"),
    ("华董汇是什么？", "高端资源对接社区"),
    ("分身托管能做什么？", "托管对话"),
    ("发现同好是做什么的？", "标签匹配附近"),
    ("如何测试人格？", "25道题"),
    ("Ame 是什么？", "同城社交"),
    ("漫游页能看到多远的人？", "3-5公里"),
    ("明天天气怎么样适合穿什么", None),
    ("土星的公转周期是多久", None),
)


async def evaluate(root: Path, rounds: int, storage: Path):
    sys.path.insert(0, str(root / "backend"))
    os.environ.update(DATA_DIR=str(storage), DATABASE_URL=f"sqlite:///{storage.as_posix()}/eval.db",
                      AUTO_SEED="false", LLM_MOCK="true", APP_DEBUG="true", ADMIN_PASSWORD="",
                      SEED_DOCS_DIR=str(root / "docs"), ENABLE_BM25="true", ENABLE_RERANK="true")
    from app.main import create_app, lifespan
    from app.services.ingestion import scan_seed_docs
    from app.services.retrieval import retrieve

    logging.disable(logging.INFO)
    app = create_app()
    async with lifespan(app):
        await scan_seed_docs(wait=True)
        durations = []
        first, top3, refused = [], [], []
        for i in range(rounds + 1):
            for query, answer in CASES:
                with app.state.db_session_factory() as session:
                    start = time.perf_counter()
                    response = await retrieve(session, query, [])
                    if not i:
                        continue
                    durations.append(1000 * (time.perf_counter() - start))
                    if answer is None:
                        refused.append(response.low_confidence)
                        continue
                    matches = [answer in (c.heading_path + " " + c.content) and not response.low_confidence
                               for c in response.chunks]
                    first.append(any(matches[:1]))
                    top3.append(any(matches[:3]))
                    if i == 1:
                        print(query, "rank", matches.index(True) + 1 if any(matches) else "miss")
        print(f"Recall@1 {statistics.mean(first):.1%}  Recall@3 {statistics.mean(top3):.1%}  "
              f"Out-of-scope refusal {statistics.mean(refused):.1%}  "
              f"median {statistics.median(durations):.2f}ms  n={len(durations)}")
    from app.db.base import get_engine
    get_engine().dispose()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    cli.add_argument("--rounds", type=int, default=5)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(evaluate(args.root.resolve(), max(1, args.rounds), Path(temp)))
