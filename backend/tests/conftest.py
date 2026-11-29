"""Test ortamı: gerçek PostgreSQL ister (TEST_DATABASE_URL, adı '_test' ile bitmeli).

Testler tabloları silip yeniden oluşturur; bu yüzden asla geliştirme ya da canlı veritabanına bağlanmaz.
"""

import os

import pytest

_url = os.environ.get("TEST_DATABASE_URL", "")
if not _url.rstrip("/").split("?")[0].endswith("_test"):
    pytest.exit("TEST_DATABASE_URL ayarlı değil ya da veritabanı adı '_test' ile bitmiyor", returncode=2)
os.environ["DATABASE_URL"] = _url

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from purpleline_api import models  # noqa: E402, F401
from purpleline_api.db import Base, engine  # noqa: E402
from purpleline_api.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _clean():
    yield
    with engine.begin() as c:
        names = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
        c.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    return TestClient(app)


_n = iter(range(1, 10_000))


@pytest.fixture
def make_user(client):
    """Kayıt olur; (token, user, headers) döndürür."""

    def _make(name: str = "Test Kişi", phone: str | None = "+905551112233", email: str | None = None):
        email = email or f"kisi{next(_n)}@ornek.com"
        r = client.post("/auth/register", json={"name": name, "email": email, "password": "gizli-sifre-1",
                                                "phone": phone})
        assert r.status_code == 201, r.text
        body = r.json()
        return body["token"], body["user"], {"Authorization": f"Bearer {body['token']}"}

    return _make
