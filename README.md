# GraphRAG 客服问答系统

基于知识图谱增强检索（GraphRAG）的中文客服问答系统，覆盖完整闭环：
**数据输入 → 模型抽取 → 图谱更新 → 增强检索 → 反馈优化**。

## 功能总览

- **数据输入**：`docs/` 目录扫描、管理后台上传 `.md/.txt`、反馈闭环中的知识补录
- **模型抽取**：LLM 逐 chunk 抽取实体/关系（9 类实体体系），Q&A 话术对完整保留
- **图谱更新**：实体别名归一 + 模糊合并 + 孤儿清理，SQLite 持久化 + NetworkX 内存图
- **增强检索**：query 改写 + 向量召回 + 图谱多跳扩展 + RRF 融合，回答带引用来源（SSE 流式）
- **反馈优化**：点赞点踩 → chunk 权重自动升降 → 知识缺口分析 → 管理员补录 → 重新摄取

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12 · FastAPI · SQLAlchemy 2 · SSE |
| LLM | OpenAI 兼容 API（base_url + api_key 可配，问答/抽取/向量模型分离配置） |
| 图谱 | NetworkX（内存）+ SQLite（持久真相） |
| 向量 | SQLite BLOB + numpy 余弦（零外部向量库） |
| 前端 | Vue 3 · TypeScript · Vite · Pinia · Element Plus · vis-network |
| 部署 | Docker Compose / Windows 本机脚本（共用根目录 `.env`） |

## 快速开始

（P8 阶段补充完整命令）

## 项目结构

（见开发文档）

## 注意事项

- **必须单 worker 运行**（`uvicorn` 默认即单 worker）：SQLite、内存图、内存向量均为单进程状态，多 worker 会导致数据不一致。
- 新增知识文档建议使用 ATX 标题（`#`/`##`）；中文编号标题（`1.`、`2.1`）也能识别，但不要与有序列表混用。
