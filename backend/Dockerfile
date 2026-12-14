# 后端镜像：单 worker（SQLite + 内存图/向量为单进程状态，禁止多 worker）
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/backend

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .

# 目录结构与开发机一致（/app/backend/app/...），
# config.py 按 __file__ 相对定位仓库根（/app），docs/ 与 data/ 由 compose 挂载
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
