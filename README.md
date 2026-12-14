# Ame · GraphRAG 智能客服

把产品手册、常见问题和客服话术变成可检索的中文知识库。访客能从回答直接查到原文，运营人员可以回看一次问答用了哪些资料，找到遗漏后补录知识。

[快速开始](#快速开始) · [管理台导览](#管理台导览) · [接入模型](#接入模型) · [检索流程](#检索流程) · [部署与升级](#部署与升级) · [测试与评测](#测试与评测)

> “我能提供活动摄影，想找周末能坐下 20 人的场地，怎么发到华董汇？”

客服把需求整理成可以直接填进资源帖的两段话。点击回答里的 `[1]`，就能核对[华董汇使用说明](docs/huadong_board.md)中的发布步骤。

![客服对话中展开「发布资源」原文，左侧按时间分组显示过往咨询](assets/readme/chat.png)

<details>
<summary>查看手机深色模式下的追问与引用</summary>

<p align="center">
  <img src="assets/readme/mobile.png" width="320" alt="访客在手机上核对资源帖的可见范围，并继续询问如何修改时间">
</p>

</details>

本文截图取自实际运行的应用。问答、图谱关系和运营记录根据仓库中的产品资料在隔离环境中编排，未使用真实客户数据。图中数值仅用于演示功能。

## 快速开始

首次体验无需 API 密钥。默认的 `LLM_MOCK=true` 会在本地生成向量、提取预设实体，并摘录匹配的原文。要获得结合用户场景组织的回答，请[接入模型](#接入模型)。

**已有数据库的用户请先[备份数据](#部署与升级)。** 以下命令均从仓库根目录执行，选择一种运行方式即可。

### Docker Compose

准备好 Docker 和 Compose。在项目根目录将 [.env.example](.env.example) 复制为 `.env`，已有配置可直接保留。

```sh
docker compose up --build -d
docker compose ps
```

后端健康检查通过后，打开 [客服对话](http://127.0.0.1:8080/chat) 或 [管理台](http://127.0.0.1:8080/admin)。容器使用独立数据卷，与本机直接运行的数据库分开。

### Windows 本机开发

推荐 Python 3.12 或 3.13、Node.js 22。首次在 PowerShell 中安装依赖。

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm --prefix frontend ci --no-fund --no-audit
```

分别启动 [后端脚本](scripts/start_backend.bat) 和 [前端脚本](scripts/start_frontend.bat)，保留两个窗口。打开 [客服对话](http://127.0.0.1:5173/chat)、[管理台](http://127.0.0.1:5173/admin) 或 [API 文档](http://127.0.0.1:5173/api/docs)。

<details>
<summary>手动启动与端口设置</summary>

在第一个终端启动后端。

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app
```

在第二个终端从仓库根目录启动前端。

```powershell
npm --prefix frontend run dev
```

本地后端固定监听 `127.0.0.1`，默认端口为 `8000`。端口被占用时，修改根目录 `.env` 中的 `APP_PORT` 并重启前后端。Vite 会将 `/api` 转发到该端口，也可用 `AME_BACKEND` 指定目标地址。若 `5173` 被占用，以 Vite 输出的地址为准。

</details>

### 验证第一条回答

1. 进入 **管理台 → 任务中心**，等待 [docs](docs/) 下的三篇文档完成入库。首次启动会自动扫描该目录。
2. 在 **客服对话** 中提问「如何在华董汇发布资源？」。点击引用编号，核对文档标题、章节和原文。
3. 选择 **有帮助** 或 **没解决**，再到 **管理台 → 反馈管理** 查看这条记录。刷新对话后仍能看到已提交的评价。

> **本机试用配置**下，`APP_DEBUG=true` 且 `ADMIN_PASSWORD` 为空时，所有能访问服务的人都能进入管理台。共享访问前请设置管理密码并关闭调试模式。

## 管理台导览

**数据概览**把七天问答趋势、待审反馈和文档任务放在同一页。点击待办项可进入对应列表，页面下方列出经常被引用的片段和高频实体。

![运营概览展示七日问答趋势、待审反馈、失败任务、高频引用片段和实体](assets/readme/stats.png)

七日趋势按 UTC 统计。**知识命中率**是完整回答中未被判为低置信的比例，不能直接衡量回答正确率。**用户满意度**是有效评价中「有帮助」的占比，已忽略的评价不参与统计。

### 从一条反馈查到原文

如果有人问「能按周六下午有空筛选场地吗？」，要先分清两个问题。用户可以在资源帖里写明时间，但现有资料是否提到按空闲时段筛选？运营人员可以沿下面的路径核对。

<details>
<summary><strong>1 · 反馈管理</strong>　找到未解决的问题</summary>

按评价和处理状态筛选，或打开「知识缺口」查看最近的低置信回答与差评。如果用户点错了评价，选择「忽略」会回滚这次评价对片段权重的影响。

![反馈列表中有按空闲时段筛选场地和多人协作编辑等未解决问题，也有已确认的回答](assets/readme/feedback.png)

</details>

<details>
<summary><strong>2 · 对话管理</strong>　核对客服当时拿到了哪些资料</summary>

搜索关键字，打开「查看对话」并展开「检索详情」。例如下面这条咨询问的是场地匹配通知。命中的资料说明分身会主动提醒，但这段原文没有说明能否按时间筛选。

![展开场地匹配通知的检索详情，查看命中实体、检索耗时、排序分数和匹配原文](assets/readme/conversations.png)

</details>

<details open>
<summary><strong>3 · 知识图谱</strong>　沿「华董汇」查看关联功能</summary>

在图谱中搜索「华董汇」，选择「二跳邻域」，可以看到发布资源、供需匹配、主动通知之间的关系。点击节点，在「关联关系」里展开证据即可查看支持这条关系的文档片段。

![以华董汇为中心的二跳图谱，展示资源发布、供需匹配和主动通知之间的联系](assets/readme/graph.png)

</details>

<details>
<summary><strong>4 · 知识文档与任务中心</strong>　补录、重试，再用原问题复测</summary>

向产品负责人核实功能后，可在「反馈管理」补录一条问答，或在「知识文档」上传修订版手册。点击任务状态查看处理步骤。部分片段抽取失败时，可以只重试失败片段。入库完成后，用原问题新建对话，确认引用指向预期章节。

![知识文档列表展示不同来源文件的片段数量、排队、抽取、重试和完成状态](assets/readme/documents.png)

</details>

### 更新知识库

支持 UTF-8 编码的 `.md` 和 `.txt`，默认每个文件上限 5 MiB。建议用 Markdown 标题划分主题，问答分别以 `Q：` 和 `A：` 开头，便于把问题与答案保留在同一片段中。

| 操作 | 系统行为 |
| --- | --- |
| 扫描目录 | 读取 `SEED_DOCS_DIR` 顶层的文档，按正文内容去重。同名文件修改后会新增一篇。 |
| 重新入库 | 重新处理数据库中保存的正文。内容相同的片段保留原反馈和权重。 |
| 替换旧版 | 先导入新版，核对引用后删除旧版。若旧文件仍在扫描目录，下次扫描会再次导入。 |
| 重启服务 | 重新执行未完成的入库任务。同一篇文档已有任务在运行时，重复申请会复用该任务。 |

## 接入模型

使用兼容 OpenAI API 的服务。编辑根目录 `.env`，填写服务商实际提供的模型名和向量维度，配置项见 [.env.example](.env.example)。

| 配置项 | 用途 |
| --- | --- |
| `LLM_BASE_URL`、`LLM_API_KEY` | 服务地址与密钥，仅在后端配置 |
| `LLM_CHAT_MODEL` | 生成客服回答 |
| `LLM_EXTRACT_MODEL` | 抽取实体和关系，改写多轮问题 |
| `LLM_EMBEDDING_MODEL`、`LLM_EMBEDDING_DIM` | 对文档和问题做向量化，维度需与模型输出一致 |
| `LLM_MOCK=false` | 启用真实模型调用 |

重启后端，在 **系统设置 → 测试连接** 验证模型可用性。使用在线模型时，处理中的文档和问题会发送给模型服务，连接测试也会发出实际请求。管理台保存的模型名和检索参数写入数据库，优先于同名环境变量。

- **从离线模式切换，或修改向量模型、维度**，请在知识文档页批量重新入库。
- **仅更换问答模型**，新回答即可使用，无需重建索引。
- **更换抽取模型**，重新入库后已有文档的图谱才会更新。

## 检索流程

前端使用 Vue 3、TypeScript、Pinia、Element Plus 和 vis-network。后端使用 FastAPI 与 SQLAlchemy，SQLite 保存文档、图谱证据、会话和任务。NetworkX 与 NumPy 在进程内执行图检索和向量检索。

| 阶段 | 处理方式 | 代码入口 |
| --- | --- | --- |
| 入库 | 分块、向量化、抽取实体与关系，按片段记录关系证据 | [入库任务](backend/app/services/ingestion.py) · [实体归并](backend/app/services/merger.py) |
| 召回 | 改写追问，并行生成查询向量和识别实体，再结合中文双字 BM25 与一至两跳图谱结果 | [关键词索引](backend/app/services/lexical.py) · [混合检索](backend/app/services/retrieval.py) |
| 排序 | 用倒数排名融合（RRF）合并候选，可按标题、词项覆盖、实体和反馈权重重排 | [检索配置](backend/app/core/config.py) |
| 回答 | 通过 SSE 流式返回正文，过滤无效引用并保存片段快照。证据不足时提示知识库暂缺相关信息 | [对话服务](backend/app/services/chat.py) |
| 反馈 | 按赞、踩次数调节片段权重，默认限制在 0.2 至 1.5 之间 | [反馈处理](backend/app/services/feedback.py) |

接入自己的客户端时，向 `POST /api/chat/stream` 发送 `{"message":"华董汇是什么？"}`，保存访客 Cookie 和 `meta` 中的 `conversation_id` 供追问使用。依次处理 `meta`、`delta`、`references` 和 `done` 事件。最终显示与存储以 `done.content` 为准，失败时处理 `error` 事件。

## 部署与升级

**保持单进程运行。** 图谱、向量、BM25 索引及管理员会话依赖同一进程。扩容前需要先解决索引同步、任务协调和会话共享。

<details>
<summary>共享部署与管理员登录</summary>

- 设置 `APP_DEBUG=false` 和独立的 `ADMIN_PASSWORD`。生产模式缺少密码时服务会拒绝启动。通过 HTTPS 同源反向代理提供访问，并设 `COOKIE_SECURE=true`。
- 代理应保留原始 Host，关闭 SSE 缓冲。参考 [Nginx 配置](frontend/nginx.conf)。跨域访问需在 `CORS_ORIGINS` 中列出可信来源。对外开放前应在网关设置访问范围、请求频率及模型调用配额。
- 管理员用 `POST /api/admin/login` 登录。后续请求使用 HttpOnly 会话 Cookie，默认有效期 8 小时。退出或重启服务会使会话失效。旧版密码请求头已停用。
- [Compose](docker-compose.yml) 默认只绑定本机，前端使用 8080，后端宿主端口由 `APP_PORT` 决定。若使用替代配置文件，将 `AME_ENV_FILE` 指向它，并用 `docker compose --env-file <文件路径> up --build -d` 同步读取端口配置。

</details>

<details>
<summary>数据保留、旧库迁移和回退</summary>

- 访客会话按浏览器 Cookie 隔离。清除 Cookie 或换设备后无法继续原会话。管理员可以查看全部会话。旧库中缺少访客归属的对话仅管理员可见。
- 删除文档后，历史回答仍保留生成时的引用快照。上传文件也会在 `DATA_DIR/uploads/` 留档。处理数据删除请求时需一并考虑历史对话、文件留档和备份。
- 升级前先停服并备份 `DATA_DIR`。若 `DATABASE_URL` 指向其他位置，还需单独备份数据库。Docker 用户请备份 `graphrag_data` 命名卷。原始知识文档和配置文件也应另行保留。
- 空库首次启动会初始化表结构。已有 SQLite 库需要迁移时，服务先在数据库同目录生成带 UTC 时间戳的 `.bak` 副本，校验后再执行 [Alembic 迁移](backend/migrations/versions/0001_workspace.py)。旧问答缺失的原文无法追补，旧图谱证据可通过重新入库建立。
- 回退时先停服，归档当前数据库、WAL 等相关文件。把备份恢复至干净目录中的原数据库路径，再启动匹配的旧版代码。备份之后产生的数据需另外保留。

</details>

## 测试与评测

安装本机开发依赖后，在仓库根目录运行。后端测试与浏览器测试默认使用临时数据库和离线模型。

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests
.\.venv\Scripts\python.exe backend/evaluate.py
npm --prefix frontend run build
Push-Location frontend
npx playwright install chromium --only-shell
npm run test:e2e
Pop-Location
```

[Playwright](frontend/playwright.config.ts) 会使用本机 18123 和 15173 端口。[离线评测](backend/evaluate.py) 预热后运行 5 轮，用 8 道知识库问题检查预期短语是否出现在首条或前三条结果中，另用 2 道库外问题检查拒答。耗时只统计检索阶段。可用 `--root` 指向含相同知识文档的另一份项目副本进行对照。

配置真实模型后，可在仓库根目录执行 `.\.venv\Scripts\python.exe -m pytest backend/tests -m live`。这组测试会重复处理文档并调用模型，可能产生费用。
