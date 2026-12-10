"""Yönetim komutu: şifre sıfırlama (sunucu terminalinden)."""

from purpleline_api import yonetim


def test_sifre_sifirla(client, make_user, monkeypatch):
    token, user, h = make_user(name="Semih", email="Semih@Ornek.com")
    assert client.get("/auth/me", headers=h).status_code == 200
    monkeypatch.setenv("PURPLELINE_YENI_SIFRE", "yepyeni-sifre-42")
    assert yonetim.sifre_sifirla("SEMIH@ornek.com") == 0
    assert client.get("/auth/me", headers=h).status_code == 401  # açık oturum kapandı
    assert client.post("/auth/login", json={"email": "semih@ornek.com", "password": "gizli-sifre-1"}).status_code == 401
    assert client.post("/auth/login", json={"email": "semih@ornek.com", "password": "yepyeni-sifre-42"}).status_code == 200
    assert yonetim.sifre_sifirla("yok@ornek.com") == 1
