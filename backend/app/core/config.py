"""全局配置：从仓库根 .env 读取，任意 CWD 均可启动。

优先级：环境变量 > .env 文件 > 代码默认值（pydantic-settings 默认行为）。
测试里通过先设置环境变量再 get_settings.cache_clear() 实现隔离。
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> 仓库根
BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------- 应用 ----------
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_debug: bool = True
    data_dir: str = "./data"
    admin_password: str = ""
    cors_origins: str = "*"

    # ---------- 数据库 ----------
    database_url: str = "sqlite:///./data/graphrag.db"

    # ---------- LLM ----------
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_chat_model: str = "gpt-4o-mini"
    llm_extract_model: str = "gpt-4o-mini"
    llm_embedding_model: str = "text-embedding-3-small"
    llm_embedding_dim: int = 1536
    llm_mock: bool = True
    llm_temperature: float = 0.2
    llm_extract_temperature: float = 0.0
    llm_timeout: int = 60
    llm_max_retries: int = 3
    llm_concurrency: int = 4

    # ---------- 摄取 ----------
    chunk_max_chars: int = 800
    chunk_overlap_chars: int = 100
    ingest_embed_batch: int = 10  # DashScope embedding 单请求上限 10 条
    auto_seed: bool = True
    seed_docs_dir: str = "./docs"
    extract_entity_fuzzy_merge: bool = True

    # ---------- 检索 ----------
    enable_query_rewrite: bool = True
    retrieval_vector_top_k: int = 10
    graph_entity_top_n: int = 5
    graph_hops: int = 1
    graph_neighbor_limit: int = 15
    rrf_k: int = 60
    context_max_chunks: int = 6
    context_max_chars: int = 3500
    low_confidence_threshold: float = 0.30

    # ---------- 反馈 ----------
    feedback_neg_factor: float = 0.85
    feedback_pos_factor: float = 1.05
    chunk_weight_min: float = 0.2
    chunk_weight_max: float = 1.5

    # ---------- 路径辅助（相对路径一律锚定仓库根，不受 CWD 影响） ----------
    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def uploads_path(self) -> Path:
        return self.data_path / "uploads"

    @property
    def seed_docs_path(self) -> Path:
        p = Path(self.seed_docs_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def resolved_database_url(self) -> str:
        """把 sqlite 相对路径转成基于仓库根的绝对路径 URL。"""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            path_part = self.database_url[len(prefix):]
            # 三斜杠后若跟盘符（Windows 绝对路径）则不再拼接
            if Path(path_part).is_absolute() or (len(path_part) > 1 and path_part[1] == ":"):
                return self.database_url
            abs_path = (BASE_DIR / path_part).resolve()
            return prefix + abs_path.as_posix()
        return self.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        raw = self.cors_origins.strip()
        if not raw or raw == "*":
            return ["*"]
        return [o.strip() for o in raw.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
