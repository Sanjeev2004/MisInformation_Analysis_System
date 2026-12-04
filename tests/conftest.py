import os
import tempfile
from pathlib import Path

import pytest

# Set before any backend import. load_dotenv() does not override existing variables.
os.environ["EMEWS_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="emews-unit-")) / "test.db")
os.environ["GROQ_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["GOOGLE_FACT_CHECK_API_KEY"] = ""
os.environ["SEED_DEMO_DATA"] = "false"
os.environ.pop("EMEWS_FORCE_AGENT", None)


@pytest.fixture(scope="session", autouse=True)
def _initialized_database():
    from backend.database import init_db

    init_db()


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as test_client:
        yield test_client
