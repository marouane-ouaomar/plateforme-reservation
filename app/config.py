import os
from pathlib import Path

ROOT = Path(os.getenv("PROJECT_ROOT", Path(__file__).resolve().parents[1]))

POSTGRES_DSN = os.getenv("POSTGRES_DSN", "postgresql://postgres:2003@localhost:5432/booking")
MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "booking")
PG_POOL_MAX = int(os.getenv("PG_POOL_MAX", "30"))
ENABLE_TEST_FLAGS = os.getenv("ENABLE_TEST_FLAGS", "1") == "1"
ENABLE_DEMO = os.getenv("ENABLE_DEMO", "1") == "1"
