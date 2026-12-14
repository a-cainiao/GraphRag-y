"""Isolated API for the browser suite. No existing environment or data store is used."""
import os
from pathlib import Path
import sys
import tempfile

import uvicorn

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        os.environ.update(DATA_DIR=root, DATABASE_URL=f"sqlite:///{Path(root).as_posix()}/test.db",
                          AUTO_SEED="true", SEED_DOCS_DIR=str(backend.parent / "docs"), LLM_MOCK="true",
                          APP_DEBUG="false", ADMIN_PASSWORD="test-admin-local", COOKIE_SECURE="false")
        uvicorn.run("app.main:app", host="127.0.0.1", port=18123, log_level="warning")
