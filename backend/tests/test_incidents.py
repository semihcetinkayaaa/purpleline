"""Arıza süreçleri: açma (alarmdan/elle), durum geçişleri, katılımcılar, kriz hattı (SERA taklit), geri bildirim."""

import re

import pytest

from purpleline_api import incidents
from purpleline_api.config import settings


@pytest.fixture
def sera(monkeypatch):
    """SERA API'sini taklit eder: gönderilen istekleri kaydeder."""
    istekler = []

    def sahte(method, path, json):
        istekler.append((method, path, json))
        if path == "/api/v1/kriz/davetler":
            return {"gorusme_id": f"g{len(istekler)}", "durum": "araniyor"}
        return {"ok": True}

    monkeypatch.setattr(incidents, "_sera", sahte)
    monkeypatch.setattr(settings, "sera_url", "https://sera.ornek")
    monkeypatch.setattr(settings, "sera_api_token", "t" * 40)
    monkeypatch.setattr(settings, "sera_agent_id", 3)
    monkeypatch.setattr(settings, "sera_kanal_id", 2)
    monkeypatch.setattr(settings, "public_api_url", "https://api.ornek")
    return istekler


def _setup(client, make_user):
    _, kurucu, owner = make_user(name="Ayşe Kurucu")
    _, uye, member = make_user(name="Burak Üye", email="burak@ornek.com", phone="+905551112244")
    _, _, yabanci = make_user(name="Dış Kişi", email="dis@ornek.com")
    client.post("/teams", headers=owner, json={"name": "Ekip", "slug": "ekip"})
    client.post("/teams/ekip/members", headers=owner, json={"email": "burak@ornek.com"})
    writer = {"X-Api-Key": client.post("/teams/ekip/tokens", headers=owner,
                                       json={"name": "n8n", "can_write_alarms": True}).json()["token"]}
    return owner, member, yabanci, writer, kurucu, uye


def test_open_from_alarm_and_manual(client, make_user):
    owner, member, yabanci, writer, kurucu, uye = _setup(client, make_user)
    alarm = client.post("/api/v1/alarms", headers=writer, json={
        "external_id": "e1", "name": "Satış durdu", "summary": "Son 30 dk sipariş yok",
        "started_at": "2026-12-08T10:00:00+03:00"}).json()
    r = client.post("/teams/ekip/incidents", headers=member, json={"alarm_id": alarm["id"], "severity": "sev1"})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["title"] == "Satış durdu" and d["summary"] == "Son 30 dk sipariş yok" and d["severity"] == "sev1"
    assert d["status"] == "open" and d["commander"]["name"] == "Burak Üye"
    assert [a["name"] for a in d["alarms"]] == ["Satış durdu"] and d["started_at"].startswith("2026-12-08T07:00")
    assert d["participants"][0]["role"] == "Arıza yöneticisi" and d["participants"][0]["status"] == "added"
    assert d["events"][0]["kind"] == "created" and d["bridge_available"] is False
    # elle açılan arıza; başlıksız olamaz
    assert client.post("/teams/ekip/incidents", headers=owner, json={}).status_code == 422
    m = client.post("/teams/ekip/incidents", headers=owner, json={"title": "Ödeme yavaş", "severity": "sev3",
                                                                    "commander_id": uye["id"]}).json()
    assert m["commander"]["id"] == uye["id"] and m["alarms"] == []
    # görünürlük: ekip dışı 404
    assert client.get(f"/teams/ekip/incidents/{d['id']}", headers=yabanci).status_code == 404
    assert client.post("/teams/ekip/incidents", headers=yabanci, json={"title": "Dış deneme"}).status_code == 404
    # liste: varsayılan aktif olanlar, sayılar
    page = client.get("/teams/ekip/incidents", headers=member).json()
    assert page["total"] == 2 and page["counts"]["open"] == 2


def test_status_flow_report_and_notes(client, make_user):
    owner, member, *_ = _setup(client, make_user)
    i = client.post("/teams/ekip/incidents", headers=owner, json={"title": "Veritabanı yavaş"}).json()
    u = lambda body: client.patch(f"/teams/ekip/incidents/{i['id']}", headers=member, json=body).json()  # noqa: E731
    assert u({"status": "investigating"})["status"] == "investigating"
    d = u({"status": "resolved", "root_cause": "İndeks eksikti", "resolution": "İndeks eklendi"})
    assert d["resolved_at"] and not d["closed_at"] and d["root_cause"] == "İndeks eksikti"
    d = u({"status": "closed", "follow_ups": "Sorgu izleme alarmı"})
    assert d["closed_at"] and d["follow_ups"]
    assert client.get("/teams/ekip/incidents", headers=member).json()["total"] == 0  # aktif değil
    assert client.get("/teams/ekip/incidents?durum=closed", headers=member).json()["total"] == 1
    d = u({"status": "investigating"})  # yeniden açıldı
    assert d["resolved_at"] is None and d["closed_at"] is None
    d = client.post(f"/teams/ekip/incidents/{i['id']}/notes", headers=member, json={"text": "Yük azaldı"}).json()
    assert d["events"][0]["kind"] == "note" and d["events"][0]["actor"] == "Burak Üye"
    assert sum(1 for e in d["events"] if e["kind"] == "status") == 4
    # silme yalnızca yönetici
    assert client.delete(f"/teams/ekip/incidents/{i['id']}", headers=member).status_code == 403
    assert client.delete(f"/teams/ekip/incidents/{i['id']}", headers=owner).status_code == 204


def test_participants_and_alarm_linking(client, make_user):
    owner, member, yabanci, writer, kurucu, uye = _setup(client, make_user)
    i = client.post("/teams/ekip/incidents", headers=owner, json={"title": "Arıza"}).json()
    base = f"/teams/ekip/incidents/{i['id']}"
    r = client.post(f"{base}/participants", headers=owner, json={"user_id": uye["id"], "role": "Veritabanı uzmanı"})
    assert r.status_code == 201 and len(r.json()["participants"]) == 2
    assert client.post(f"{base}/participants", headers=owner, json={"user_id": uye["id"]}).status_code == 409
    dis_id = client.get("/auth/me", headers=yabanci).json()["id"]
    assert client.post(f"{base}/participants", headers=owner, json={"user_id": dis_id}).status_code == 400
    p = r.json()["participants"][1]
    assert p["phone"].startswith("+905") and "*" in p["phone"]  # telefon maskeli
    a = client.post("/api/v1/alarms", headers=writer, json={"external_id": "e9", "name": "Disk doluyor"}).json()
    d = client.post(f"{base}/alarms/{a['id']}", headers=member).json()
    assert [x["name"] for x in d["alarms"]] == ["Disk doluyor"]
    d = client.delete(f"{base}/alarms/{a['id']}", headers=member).json()
    assert d["alarms"] == []
    d = client.delete(f"{base}/participants/{p['id']}", headers=member).json()
    assert len(d["participants"]) == 1


def test_bridge_call_and_sera_callbacks(client, make_user, sera):
    owner, member, yabanci, writer, kurucu, uye = _setup(client, make_user)
    i = client.post("/teams/ekip/incidents", headers=owner, json={"title": "Ödeme hatası", "severity": "sev1",
                                                                     "summary": "Ödemeler başarısız"}).json()
    base = f"/teams/ekip/incidents/{i['id']}"
    client.post(f"{base}/participants", headers=owner, json={"user_id": uye["id"], "role": "Ödeme uzmanı"})
    d = client.post(f"{base}/call", headers=owner, json={}).json()
    assert d["bridge_available"] is True and d["status"] == "investigating"
    assert [p["status"] for p in d["participants"]] == ["calling", "calling"]
    davetler = [j for m, path, j in sera if path == "/api/v1/kriz/davetler"]
    assert len(davetler) == 2
    burak = next(x for x in davetler if x["kisi_adi"] == "Burak")
    assert burak["telefon"] == "+905551112244" and burak["oda"] == f"pl-1-{i['id']}"
    assert burak["kriz"]["onem"] == "kritik" and burak["kriz"]["rol"] == "Ödeme uzmanı" and burak["dogrudan"] is False
    assert burak["agent_id"] == 3 and burak["kanal_id"] == 2  # SERA'da varsayılan yok: ikisi de gönderilir
    token = re.search(r"/incident-callbacks/([A-Za-z0-9_-]+)$", burak["geri_bildirim_url"]).group(1)
    # zaten aranan kişiyi yeniden çağırmak: kimse kalmadı
    assert client.post(f"{base}/call", headers=owner, json={}).status_code == 409

    cb = lambda olay, **kw: client.post(f"/api/v1/incident-callbacks/{token}", json={"olay": olay, **kw})  # noqa: E731
    assert client.post("/api/v1/incident-callbacks/yanlis-anahtar-yanlis-anahtar", json={"olay": "katildi"}).status_code == 404
    assert cb("katildi").status_code == 204
    d = client.get(base, headers=member).json()
    bp = next(p for p in d["participants"] if p["name"] == "Burak Üye")
    assert bp["status"] == "joined" and bp["joined_at"] and d["joined_count"] == 1
    cb("ulasilamadi")  # geç gelen bildirim katılanı geri götürmez
    assert next(p for p in client.get(base, headers=member).json()["participants"] if p["name"] == "Burak Üye")["status"] == "joined"
    # hat kontrolü
    d = client.post(f"{base}/participants/{bp['id']}/bridge", headers=member, json={"action": "mute"}).json()
    assert next(p for p in d["participants"] if p["id"] == bp["id"])["muted"] is True
    assert sera[-1][1] == "/api/v1/kriz/katilimcilar/g2"  # Burak ikinci arandı: SERA görüşme kimliği g2
    assert sera[-1][2] == {"islem": "sessiz"}
    cb("ayrildi")
    d = client.get(base, headers=member).json()
    bp = next(p for p in d["participants"] if p["name"] == "Burak Üye")
    assert bp["status"] == "left" and bp["left_at"]
    # hatta olmayanı sessize alma
    assert client.post(f"{base}/participants/{bp['id']}/bridge", headers=member, json={"action": "mute"}).status_code == 409
    kinds = [e["kind"] for e in d["events"]]
    assert "joined" in kinds and "left" in kinds and "mute" in kinds
    # gelemiyor: not kaydedilir
    ay = next(x for x in davetler if x["kisi_adi"] == "Ayşe")
    t2 = re.search(r"/incident-callbacks/([A-Za-z0-9_-]+)$", ay["geri_bildirim_url"]).group(1)
    client.post(f"/api/v1/incident-callbacks/{t2}", json={"olay": "gelemiyor", "not": "Yoldayım, 20 dk sonra"})
    ap = next(p for p in client.get(base, headers=member).json()["participants"] if p["name"] == "Ayşe Kurucu")
    assert ap["status"] == "declined" and "20 dk" in ap["note"]


def test_direct_connect_only_self_and_no_phone(client, make_user, sera):
    owner, member, yabanci, writer, kurucu, uye = _setup(client, make_user)
    _, nophone, _ = make_user(name="Telefonsuz", email="tel@ornek.com", phone=None)
    client.post("/teams/ekip/members", headers=owner, json={"email": "tel@ornek.com"})
    i = client.post("/teams/ekip/incidents", headers=owner, json={"title": "Arıza"}).json()
    base = f"/teams/ekip/incidents/{i['id']}"
    d = client.post(f"{base}/participants", headers=owner, json={"user_id": uye["id"]}).json()
    d = client.post(f"{base}/participants", headers=owner, json={"user_id": nophone["id"]}).json()
    ids = {p["name"]: p["id"] for p in d["participants"]}
    # başkasını doğrudan bağlamak yasak
    assert client.post(f"{base}/call", headers=owner, json={"participant_ids": [ids["Burak Üye"]], "direct": True}).status_code == 403
    d = client.post(f"{base}/call", headers=owner, json={"participant_ids": [ids["Ayşe Kurucu"]], "direct": True}).json()
    assert sera[-1][2]["dogrudan"] is True
    d = client.post(f"{base}/call", headers=owner, json={"participant_ids": [ids["Telefonsuz"]]}).json()
    t = next(p for p in d["participants"] if p["name"] == "Telefonsuz")
    assert t["status"] == "unreached" and "Telefon" in t["note"]
    # kapalı arızada hat açılmaz
    client.patch(base, headers=owner, json={"status": "closed"})
    assert client.post(f"{base}/call", headers=owner, json={}).status_code == 409
