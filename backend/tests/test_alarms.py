"""Alarm geçmişi: yazma izni, tekrar gönderime dayanıklılık, durum geçişleri, sıralama, görünürlük."""


def _setup(client, make_user):
    _, _, owner = make_user(name="Kurucu")
    _, _, member = make_user(name="Üye Kişi", email="uye@ornek.com")
    client.post("/teams", headers=owner, json={"name": "Ekip", "slug": "ekip"})
    client.post("/teams/ekip/members", headers=owner, json={"email": "uye@ornek.com"})
    r = client.post("/teams/ekip/tokens", headers=owner, json={"name": "n8n", "can_write_alarms": True})
    writer = {"X-Api-Key": r.json()["token"]}
    assert r.json()["can_write_alarms"] is True
    reader = {"X-Api-Key": client.post("/teams/ekip/tokens", headers=owner, json={"name": "agent"}).json()["token"]}
    return owner, member, writer, reader


def _alarm(client, h, ext, name="Satış durdu", severity="kritik", started="2026-11-29T10:00:00+03:00"):
    return client.post("/api/v1/alarms", headers=h, json={
        "external_id": ext, "name": name, "severity": severity, "summary": "Son 30 dakikada sipariş yok", "started_at": started})


def _call(client, h, alarm_id, seq, outcome, person="Ayşe", role="birincil nöbetçi", **kw):
    return client.post(f"/api/v1/alarms/{alarm_id}/calls", headers=h, json={
        "seq": seq, "person_name": person, "role": role, "outcome": outcome, **kw})


def test_write_permission_required(client, make_user):
    owner, _, writer, reader = _setup(client, make_user)
    assert _alarm(client, reader, "x1").status_code == 403
    assert _alarm(client, {"Authorization": owner["Authorization"]}, "x1").status_code == 401  # web oturumu değil
    assert _alarm(client, writer, "x1").status_code == 201
    # okuma anahtarı listeyi okuyabilir
    assert len(client.get("/api/v1/alarms", headers=reader).json()) == 1
    # izin sonradan açılıp kapatılabilir
    tokens = client.get("/teams/ekip/tokens", headers=owner).json()
    agent = next(t for t in tokens if t["name"] == "agent")
    assert client.patch(f"/teams/ekip/tokens/{agent['id']}", headers=owner, json={"can_write_alarms": True}).json()["can_write_alarms"]
    assert _alarm(client, reader, "x2").status_code == 201


def test_escalation_flow_and_idempotency(client, make_user):
    owner, member, writer, _ = _setup(client, make_user)
    a = _alarm(client, writer, "exec-1").json()
    assert a["status"] == "calling" and a["call_count"] == 0
    assert _alarm(client, writer, "exec-1").json()["id"] == a["id"]  # tekrar: aynı kayıt
    r = _call(client, writer, a["id"], 1, "escalated", reason="telefonu açmadı", call_result="no_answer", duration_secs=0)
    assert r.status_code == 201 and r.json()["status"] == "calling"
    _call(client, writer, a["id"], 1, "escalated")  # aynı görüşme tekrar: eklenmez
    r = _call(client, writer, a["id"], 2, "acknowledged", person="Burak", role="yedek nöbetçi",
              reason="alarmı üstlendi", call_result="answered", duration_secs=95,
              summary="Burak alarmı üstlendi, ödeme sistemini kontrol edecek.")
    d = r.json()
    assert d["status"] == "acknowledged" and d["acknowledged_by"] == "Burak" and d["call_count"] == 2
    assert [c["seq"] for c in d["calls"]] == [1, 2] and "ödeme" in d["calls"][1]["summary"]
    # web: ekip üyesi ayrıntıyı görür
    w = client.get(f"/teams/ekip/alarms/{a['id']}", headers=member).json()
    assert w["calls"][0]["reason"] == "telefonu açmadı"
    # kimseye ulaşılamayan alarm
    b = _alarm(client, writer, "exec-2").json()
    _call(client, writer, b["id"], 1, "escalated")
    assert _call(client, writer, b["id"], 2, "unreached", person="Semih", role="sabit yedek").json()["status"] == "unreached"
    # başka ekibin alarmına görüşme eklenemez
    _, _, other = make_user(name="Başka")
    client.post("/teams", headers=other, json={"name": "Diğer", "slug": "diger"})
    ow = {"X-Api-Key": client.post("/teams/diger/tokens", headers=other, json={"name": "yazici", "can_write_alarms": True}).json()["token"]}
    assert _call(client, ow, a["id"], 3, "acknowledged").status_code == 404
    assert client.get(f"/teams/ekip/alarms/{a['id']}", headers=other).status_code == 404


def test_list_sorting_filtering(client, make_user):
    owner, _, writer, _ = _setup(client, make_user)
    ids = {}
    for ext, name, sev, t in [("e1", "Disk doluyor", "kritik", "2026-11-27T10:00:00+03:00"),
                              ("e2", "API yavaşladı", "uyari", "2026-11-29T09:00:00+03:00"),
                              ("e3", "Satış durdu", "kritik", "2026-11-28T10:00:00+03:00")]:
        ids[ext] = _alarm(client, writer, ext, name, sev, t).json()["id"]
    _call(client, writer, ids["e1"], 1, "acknowledged")
    names = lambda r: [x["name"] for x in r.json()["items"]]  # noqa: E731
    assert names(client.get("/teams/ekip/alarms", headers=owner)) == ["API yavaşladı", "Satış durdu", "Disk doluyor"]
    assert names(client.get("/teams/ekip/alarms?sirala=eski", headers=owner)) == ["Disk doluyor", "Satış durdu", "API yavaşladı"]
    assert names(client.get("/teams/ekip/alarms?sirala=onem", headers=owner)) == ["Satış durdu", "Disk doluyor", "API yavaşladı"]
    r = client.get("/teams/ekip/alarms?durum=acknowledged", headers=owner).json()
    assert [x["name"] for x in r["items"]] == ["Disk doluyor"] and r["total"] == 1
    assert r["counts"] == {"calling": 2, "acknowledged": 1, "unreached": 0}
    assert client.get("/teams/ekip/alarms?sirala=kotu", headers=owner).status_code == 422
    r = client.get("/teams/ekip/alarms?limit=1&offset=1", headers=owner).json()
    assert r["total"] == 3 and [x["name"] for x in r["items"]] == ["Satış durdu"]
