"""Purpleline MCP: kimlik, izinler, onay adımı, nöbet devri/ekleme, arıza açma, kriz hattına çağırma."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from purpleline_api import incidents
from purpleline_api.config import settings
from purpleline_api.main import app


@pytest.fixture(scope="session")
def _mcp_client():
    # Yaşam döngüsü (MCP oturum yöneticisi) çalışsın; bir süreçte yalnızca bir kez başlatılabilir
    with TestClient(app) as c:
        yield c


@pytest.fixture
def mcp_client(_mcp_client):
    return _mcp_client


@pytest.fixture
def sera(monkeypatch):
    istekler = []

    def sahte(method, path, json):
        istekler.append((method, path, json))
        return {"gorusme_id": f"g{len(istekler)}"}

    monkeypatch.setattr(incidents, "_sera", sahte)
    monkeypatch.setattr(settings, "sera_url", "https://sera.ornek")
    monkeypatch.setattr(settings, "sera_api_token", "t" * 40)
    monkeypatch.setattr(settings, "public_api_url", "https://api.ornek")
    return istekler


_id = iter(range(1, 10_000))


def arac(client, anahtar, ad, **args):
    r = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {anahtar}", "Accept": "application/json, text/event-stream",
                 "Content-Type": "application/json", "MCP-Protocol-Version": "2025-06-18"},
        json={"jsonrpc": "2.0", "id": next(_id), "method": "tools/call", "params": {"name": ad, "arguments": args}},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "result" in body, body
    return body["result"]["content"][0]["text"]


def _setup(client, make_user):
    _, _, owner = make_user(name="Ayşe Kurucu")
    _, burak, _ = make_user(name="Burak Yılmaz", email="burak@ornek.com", phone="+905551112244")
    _, berk, _ = make_user(name="Berk Kaya", email="berk@ornek.com", phone=None)
    client.post("/teams", headers=owner, json={"name": "Ekip", "slug": "ekip"})
    for e in ("burak@ornek.com", "berk@ornek.com"):
        client.post("/teams/ekip/members", headers=owner, json={"email": e})
    def anahtar(**izin):
        return client.post("/teams/ekip/tokens", headers=owner, json={"name": "SERA", **izin}).json()["token"]
    okuma = anahtar()
    yazma = anahtar(can_manage_shifts=True, can_manage_incidents=True)
    ayse = client.get("/auth/me", headers=owner).json()
    simdi = datetime.now(UTC)
    r = client.post("/teams/ekip/shifts", headers=owner, json={
        "user_id": ayse["id"], "level": 1, "starts_at": (simdi - timedelta(hours=2)).isoformat(),
        "ends_at": (simdi + timedelta(hours=6)).isoformat()})
    assert r.status_code == 201, r.text
    return owner, okuma, yazma, ayse, burak, berk


def test_auth_and_permissions(mcp_client, make_user):
    owner, okuma, yazma, *_ = _setup(mcp_client, make_user)
    r = mcp_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                        headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401
    r = mcp_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                        headers={"Authorization": "Bearer pl_" + "x" * 40, "Accept": "application/json, text/event-stream"})
    assert r.status_code == 401
    assert "Birincil nöbetçi: Ayşe Kurucu" in arac(mcp_client, okuma, "nobetci_kim")
    assert "izni yok" in arac(mcp_client, okuma, "nobet_devret", yeni_kisi="Burak", onaylandi=True)
    assert "izni yok" in arac(mcp_client, okuma, "ariza_ac", baslik="Deneme", onaylandi=True)
    # izin sonradan açılabilir
    tokens = mcp_client.get("/teams/ekip/tokens", headers=owner).json()
    t = next(x for x in tokens if not x["can_manage_shifts"])
    r = mcp_client.patch(f"/teams/ekip/tokens/{t['id']}", headers=owner, json={"can_manage_shifts": True})
    assert r.json()["can_manage_shifts"] is True and r.json()["can_write_alarms"] is False
    # API'nin diğer yolları MCP kapısından etkilenmez
    assert mcp_client.get("/health").json() == {"status": "ok"}


def test_shift_handover_and_add(mcp_client, make_user):
    owner, okuma, yazma, ayse, burak, berk = _setup(mcp_client, make_user)
    onizleme = arac(mcp_client, yazma, "nobet_devret", yeni_kisi="Burak")
    assert onizleme.startswith("ONAY GEREKİYOR") and "Burak Yılmaz" in onizleme
    assert "Ayşe Kurucu" in arac(mcp_client, okuma, "nobetci_kim")  # onaysız değişmedi
    # belirsiz ad
    assert "birden fazla" in arac(mcp_client, yazma, "nobet_devret", yeni_kisi="B", onaylandi=True) or \
        "yok" in arac(mcp_client, yazma, "nobet_devret", yeni_kisi="Bxyz", onaylandi=True)
    sonuc = arac(mcp_client, yazma, "nobet_devret", yeni_kisi="burak", onaylandi=True)
    assert sonuc.startswith("Tamam") and "geçti" in sonuc
    assert "Birincil nöbetçi: Burak Yılmaz" in arac(mcp_client, okuma, "nobetci_kim")
    vardiyalar = mcp_client.get("/teams/ekip/shifts", headers=owner).json()
    assert len(vardiyalar) == 2  # bölündü: Ayşe'nin geçmiş kısmı + Burak'ın kalan kısmı
    assert any("MCP · SERA" in (v["note"] or "") for v in vardiyalar)
    # telefonu olmayan kişiye devirde uyarı
    assert "telefonu kayıtlı değil" in arac(mcp_client, yazma, "nobet_devret", yeni_kisi="Berk")
    # nöbet ekleme: çakışma reddedilir, geçerli olan eklenir
    yarin = (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%d")
    assert "zaten birincil nöbetçi var" in arac(mcp_client, yazma, "nobet_ekle", kisi="Berk", baslangic=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M"),
                           bitis=f"{yarin}T23:00", onaylandi=True)
    on = arac(mcp_client, yazma, "nobet_ekle", kisi="Berk", baslangic=f"{yarin}T09:00", bitis=f"{yarin}T18:00", seviye="yedek")
    assert on.startswith("ONAY GEREKİYOR")
    assert "eklendi" in arac(mcp_client, yazma, "nobet_ekle", kisi="Berk", baslangic=f"{yarin}T09:00",
                             bitis=f"{yarin}T18:00", seviye="yedek", onaylandi=True)
    takvim = arac(mcp_client, okuma, "nobet_takvimi", gun=3)
    assert "yedek: Berk Kaya" in takvim


def test_incident_flow_and_bridge(mcp_client, make_user, sera):
    owner, okuma, yazma, ayse, burak, berk = _setup(mcp_client, make_user)
    assert arac(mcp_client, yazma, "ariza_ac", baslik="Ödeme hataları", onem="kritik").startswith("ONAY GEREKİYOR")
    sonuc = arac(mcp_client, yazma, "ariza_ac", baslik="Ödeme hataları", onem="kritik", yonetici="Ayşe",
                 ozet="Ödemeler başarısız", onaylandi=True)
    assert "numaralı arıza açıldı" in sonuc
    no = int(sonuc.split(",")[1].split()[0])
    web = mcp_client.get(f"/teams/ekip/incidents/{no}", headers=owner).json()
    assert web["severity"] == "sev1" and web["commander"]["name"] == "Ayşe Kurucu"
    assert web["events"][0]["actor"] == "MCP · SERA"
    assert "eklendi" in arac(mcp_client, yazma, "arizaya_kisi_ekle", ariza_no=no, kisi="Burak", rol="Ödeme uzmanı")
    on = arac(mcp_client, yazma, "kriz_hattina_cagir", ariza_no=no, kisiler=["Burak", "Berk"])
    assert on.startswith("ONAY GEREKİYOR") and "Berk Kaya" in on and "aranamaz" in on and not sera
    sonuc = arac(mcp_client, yazma, "kriz_hattina_cagir", ariza_no=no, kisiler=["Burak", "Berk"], onaylandi=True)
    assert "SERA arıyor: Burak Yılmaz" in sonuc and "Berk Kaya" in sonuc
    assert [p[1] for p in sera] == ["/api/v1/kriz/davetler"] and sera[0][2]["telefon"] == "+905551112244"
    detay = arac(mcp_client, okuma, "ariza_detayi", ariza_no=no)
    assert "Burak Yılmaz aranıyor" in detay and "Berk Kaya ulaşılamadı" in detay and "+90" not in detay
    assert "inceleniyor" in arac(mcp_client, okuma, "arizalar")
    assert "Not" in arac(mcp_client, yazma, "arizaya_not_ekle", ariza_no=no, not_metni="Sağlayıcı 503 dönüyor")
    assert "çözüldü" in arac(mcp_client, yazma, "ariza_durumu_degistir", ariza_no=no, durum="çözüldü", onaylandi=True)
    assert "Süren arıza yok" in arac(mcp_client, okuma, "arizalar")
    # kişiyi arama (bilgilendirme)
    assert "telefonu kayıtlı değil" in arac(mcp_client, yazma, "kisiyi_ara", kisi="Berk", konu="Bilgi", mesaj="x", onaylandi=True)
    assert "arıyor" in arac(mcp_client, yazma, "kisiyi_ara", kisi="Burak", konu="Ödeme servisi",
                            mesaj="Ödeme servisine bakabilir misin?", onaylandi=True)
    assert sera[-1][1] == "/api/v1/aramalar" and sera[-1][2]["alarm"]["ad"] == "Ödeme servisi"
    assert "bulunamadı" in arac(mcp_client, okuma, "ariza_detayi", ariza_no=99999)
