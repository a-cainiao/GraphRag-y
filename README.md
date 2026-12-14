# Ame · GraphRAG 客服问答

中文客服与知识运营后台。客服页支持流式回答、可点击原文、反馈、历史搜索与改名、手机布局和浅色/深色主题。管理台提供数据概览、知识文档、知识图谱、任务中心、对话管理、反馈管理与系统设置。

## 本地运行

推荐 Python 3.12 或 3.13、Node.js 22。首次在项目根目录执行以下 PowerShell 命令。已有配置文件会保留。

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm --prefix frontend ci --no-fund --no-audit
```

分别运行 [启动后端](scripts/start_backend.bat) 和 [启动前端](scripts/start_frontend.bat)，或在两个终端中执行下列命令。

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app
# 第二个终端从项目根目录运行
npm --prefix frontend run dev
```

- [客服对话](http://localhost:5173/chat) 支持按 Enter 发送、Shift + Enter 换行。默认模拟模型会摘录首条匹配资料。首次运行请等待三篇示例文档完成入库。
- [管理台](http://localhost:5173/admin) 中的任务中心显示每一步耗时和错误。支持 UTF-8 的 Markdown 或 TXT 文件，默认每篇上限 5 MiB。上传、扫描及手工问答补录共用入库流程。
- [API 文档](http://localhost:5173/api/docs) 和 [健康检查](http://localhost:5173/api/health) 由后端提供。浏览器使用同源 `/api` 代理。如果默认 8000 端口不可用，在根目录 `.env` 修改 `APP_PORT` 并重启两个服务。Vite 也可通过 `AME_BACKEND` 指定后端地址。
- 默认本地配置使用 `APP_DEBUG=true` 且管理密码留空，任何能访问服务的人均可进入后台。**仅限本机试用**。需要登录时请设置 `ADMIN_PASSWORD` 并重启。

## Docker Compose

先创建根目录 `.env`，然后运行 `docker compose up --build -d`。也可用 `AME_ENV_FILE` 指定替代文件。容器使用持久卷 `graphrag_data` 和只读 `docs/`，与本机直接运行的数据分开。默认仅绑定本机的 [前端 8080](http://127.0.0.1:8080/chat) 和后端 8000，后端健康后才启动前端。不要同时在相同端口启动两个实例。

**部署到共享环境前**请设置 `APP_DEBUG=false`、独立的强管理密码，并通过 HTTPS 同源反向代理访问，设置 `COOKIE_SECURE=true`。生产模式下管理密码为空将阻止服务启动。代理需保留浏览器的原始 Host，关闭 SSE 缓冲，示例见 [nginx.conf](frontend/nginx.conf)。跨域访问需要明确配置可信来源，默认仅同源。匿名问答对可访问该网站的人开放。对公网开放前应在网关配置调用配额、请求频率限制与访问范围。

## 身份、隐私和升级

- 管理员通过 `POST /api/admin/login` 登录。后续请求携带 HttpOnly 会话 Cookie，默认有效期 8 小时。退出登录或服务重启即失效。旧的密码请求头已停用。文档、任务、图谱、统计与运营接口统一校验管理员权限。
- 聊天按浏览器 Cookie 隔离。清除 Cookie 或换设备后无法继续原会话。管理员可在对话管理中查看全部记录。不要把非公开资料加入向公众开放的知识库。
- 新回答保留当时的片段文本、来源及检索记录。文档更新或删除后，历史会话仍可查看这些快照。上传文件还会在数据目录的 `uploads/` 下留档。处理数据删除请求时需同时考虑会话、留档和备份。
- 旧库原本没有访客归属，升级后原会话仅管理员可见。未留存原文的旧消息保留正文，不以新内容替代历史引用。旧图谱若缺少片段证据，重新入库相关文档即可建立溯源。
- 首次启动空库会初始化最新表结构。升级已有 SQLite 库时，系统先在数据库同目录生成带 UTC 时间戳的 `.bak`，检查副本后执行 Alembic 迁移。升级前请另行备份整个数据目录。回退时先停止服务，归档当前数据目录和 WAL 相关文件，将旧版副本恢复到干净目录的原数据库路径，再启动匹配的旧版代码。备份之后产生的数据需另行保留。

## 模型及检索

详细配置见 [.env.example](.env.example)。接入真实模型请填写服务地址、密钥、问答/抽取/向量模型名及向量维度，设 `LLM_MOCK=false` 并重启。切换模型或离开模拟模式后需重新入库全部文档。真实模型会收到用于处理的文档和问题，连接测试也会发出实际请求。

系统设置可测试连接并更新问答模型、抽取模型、检索参数。更改保存在数据库中，优先于同名环境变量，密钥仅由环境提供。

1. 解析标题和问答对，分块、向量化、抽取实体与关系。支持 ATX 标题、中文编号和独立成行的 `Q：`、`A：`。
2. 数据库任务记录可跨重启恢复，未完成任务会重新开始。同一文档复用进行中的任务，部分失败可在任务中心只重试失败片段。相同内容的片段保留原反馈与权重。
3. 查询改写后并行请求向量和实体。中文双字 BM25、向量与一至两跳图谱结果经 RRF 融合，可用本地规则根据标题、词项覆盖、实体和反馈权重重排。没有合适证据时明确告知用户。
4. SSE 返回 meta、delta、references、done 或 error。最终正文以 done.content 为准。对话管理可查看原始问题、改写、片段、图谱关系、模型与耗时。
5. 满意度按有效反馈中好评占比计算，命中率按完整回答中非低置信的占比计算，七日趋势按 UTC 汇总。反馈通过 `clamp(0.85^踩 × 1.05^赞, 0.2, 1.5)` 调节片段权重。忽略反馈会回滚计数。

当前保留单进程部署。SQLite、NetworkX、NumPy、内存 BM25 索引和管理员会话需要在同一进程内保持一致。扩容到多进程前应先迁移会话、任务协调和索引存储，并做容量测试。

## 测试与评测

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests
.\.venv\Scripts\python.exe backend/evaluate.py
npm --prefix frontend run build
Set-Location frontend
npx playwright install chromium --only-shell
npm run test:e2e
```

默认后端测试和浏览器测试都使用模拟模型及临时数据库。Playwright 自动启动 18123 和 15173 端口的测试实例。真实模型测试需配置真实服务并单独运行 `python -m pytest backend/tests -m live`。

[离线检索评测](backend/evaluate.py) 使用 8 道知识问答和 2 道库外问题。先预热一轮，再测 5 轮，按预期短语是否出现在目标片段正文或标题路径统计首位和前三命中。耗时只包括检索，不含生成、网络和首次索引构建。用 `--root` 指向另一份带有相同知识文档及 backend/app 的项目副本即可对照。样例结果不能代表真实用户流量下的回答准确率。
