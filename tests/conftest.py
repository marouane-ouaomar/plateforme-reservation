import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def nettoyage():
    yield
    with db.pg() as conn:
        conn.execute("DELETE FROM reservation WHERE email_client LIKE '%@test.local'")
        conn.execute("DELETE FROM hotel WHERE hotel_id >= 9000")
    db.hotels().delete_many({"_id": {"$gte": 9000}})
    db.avis().delete_many({"auteur.prenom": "TestAvis"})
