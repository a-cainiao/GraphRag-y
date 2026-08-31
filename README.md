# GraphRAG 客服问答系统

基于知识图谱增强检索（GraphRAG）的中文客服问答系统，覆盖完整闭环：
**数据输入 → 模型抽取 → 图谱更新 → 增强检索 → 反馈优化**。

```
docs/ 知识文档（.md）
   │ 上传 / 目录扫描 / 反馈补录（后台任务）
   ▼
[摄取] 解析 → 结构感知分块 → LLM 实体/关系抽取 → 实体归并 → 图谱增量更新(SQLite+NetworkX) → 向量化
   ▼
[检索] query 改写 → 向量召回×chunk权重 → 查询实体匹配 → 图谱多跳扩展 → RRF 融合 → 上下文组装
   ▼
[回答] SSE 流式 + [n] 引用来源 + 低置信致歉
   ▼
[反馈] 👍/👎 → chunk 权重自动升降 → 管理台审查 → 知识缺口分析 → 补录知识 → 重新摄取（闭环）
```

## 功能总览

| 环节 | 实现 |
|---|---|
| 数据输入 | `docs/` 目录扫描（启动自动 + 手动触发）、后台上传 `.md/.txt`、反馈闭环补录 |
| 模型抽取 | LLM 逐 chunk 抽取实体（9 类体系）/关系，Q&A 话术对完整保留不切碎 |
| 图谱更新 | 别名归一 + 同类型模糊合并（difflib≥0.85）+ 孤儿清理 + 管理台手工合并 |
| 增强检索 | 向量 × 反馈权重 + 图谱多跳扩展 + RRF 融合，回答带可点击引用与图路径标记 |
| 反馈优化 | `weight=clamp(0.85^踩×1.05^赞, 0.2, 1.5)` 自动调权；dismissed 回滚；全量重算幂等；缺口分析驱动补录 |

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12 · FastAPI · SQLAlchemy 2 · SSE · asyncio 后台任务 |
| LLM | OpenAI 兼容 API（base_url + api_key 可配；问答/抽取/向量模型分离配置；内置 Mock 模式） |
| 图谱 | NetworkX 内存图（MultiDiGraph）+ SQLite 持久真相（全量重载，规避双写不一致） |
| 向量 | SQLite float32 BLOB + numpy 余弦（零外部向量库） |
| 前端 | Vue 3 · TypeScript · Vite · Pinia · Element Plus · vis-network |
| 部署 | Docker Compose / Windows bat 脚本，共用根目录 `.env` |

## 快速开始

### 方式一：本机直接运行（Windows）

```bat
:: 1. 准备配置（首次）
copy .env.example .env
::    编辑 .env：填 LLM_BASE_URL / LLM_API_KEY / LLM_CHAT_MODEL 等
::    （不填真实 API 也可跑通：默认 LLM_MOCK=true 用内置 Mock）

:: 2. 初始化后端环境（首次）
python -m venv .venv
.venv\Scripts\pip install -r backend\requirements.txt

:: 3. 启动（双击 scripts 里的两个 bat，或命令行）
scripts\start_backend.bat    :: 后端 http://127.0.0.1:8000 （API 文档 /api/docs）
scripts\start_frontend.bat   :: 前端 http://localhost:5173
```

### 方式二：Docker Compose

```bash
cp .env.example .env   # 填入 LLM 配置
docker compose up --build -d
# 前端 http://localhost:8080 ，后端 http://localhost:8000
```

### 启动后

1. 打开前端对话页即可提问（首次启动会自动摄取 `docs/` 下的知识文档，管理后台可见任务进度）
2. 管理后台：右上角「管理后台」→ 密码取自 `.env` 的 `ADMIN_PASSWORD`（留空为开发模式直接进入）
3. 配置真实 LLM 后将 `LLM_MOCK=false`，重启后端重新摄取（管理台「重新摄取」按钮）以获得真实的抽取与问答质量

## 配置（.env，全部有默认值）

```ini
# LLM（OpenAI 兼容）
LLM_BASE_URL=https://api.deepseek.com/v1     # 或通义/智谱/Kimi/OpenAI 等
LLM_API_KEY=sk-xxx
LLM_CHAT_MODEL=deepseek-chat                 # 问答模型
LLM_EXTRACT_MODEL=deepseek-chat              # 抽取/改写模型（可与问答不同）
LLM_EMBEDDING_MODEL=text-embedding-v3        # 向量模型（维度按 provider 修改 LLM_EMBEDDING_DIM）
LLM_MOCK=true                                # 开发/测试用 Mock

# 应用
ADMIN_PASSWORD=                              # 管理台密码，空=不校验
DATA_DIR=./data                              # SQLite 与上传文件目录

# 摄取 / 检索 / 反馈参数见 .env.example 注释
```

> **换 embedding 模型后**：chunks 会记录 embedding_model，不匹配的旧向量自动失效，
> 在管理台对文档点「重新摄取」即可用新模型重建。

## 项目结构

```
docs/                知识文档（md）
data/                运行时数据（gitignore）：SQLite、上传留档
backend/app/
  ├ core/            配置(.env)/日志/文本工具
  ├ db/              SQLAlchemy 引擎与 9 张表模型
  ├ llm/             OpenAI 兼容客户端 + Mock + 全部 prompt
  ├ storage/         图内存态 / 向量内存态 / 运行时单例
  ├ services/        chunker│extractor│merger│ingestion│retrieval│chat│feedback
  └ api/             health│chat│documents│jobs│graph│feedback│stats│admin
frontend/src/
  ├ views/           ChatView + admin/{Login,Documents,Graph,Feedback,Stats}
  ├ components/      消息/引用/反馈条/会话列表/图谱画布等
  ├ stores/          Pinia（chat）
  └ api/             SSE 与 REST 封装
scripts/             Windows 启动脚本
```

## 测试

```bash
cd backend
../.venv/Scripts/python -m pytest            # Mock 模式全量单测
../.venv/Scripts/python -m pytest -m live    # 接真实 LLM 的端到端（需配 .env 并先摄取）
```

## 注意事项

1. **必须单 worker 运行**（默认即是）：SQLite、内存图、内存向量均为单进程状态，多 worker 会数据不一致
2. **新增知识文档建议用 ATX 标题**（`#`/`##`）；中文编号（`1.`、`2.1`）也能识别，但避免与有序列表混用
3. **Q&A 话术**请保持 `Q：`/`A：` 行格式，系统会保证整对不切碎、直达引用
4. SSE 已处理 nginx 缓冲（`proxy_buffering off`）与心跳，生产可直接置于反向代理后
