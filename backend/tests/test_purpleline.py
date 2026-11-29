"""Purpleline uçtan uca testleri: üyelik, ekip görünürlüğü, roller, vardiyalar, entegrasyon API'si."""

from datetime import UTC, datetime, timedelta


def iso(dt: datetime) -> str:
    return dt.isoformat()


def hour(offset_h: float) -> datetime:
    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    return base + timedelta(hours=offset_h)


# --------------------------------------------------------------------------- üyelik


def test_register_login_and_phone_normalization(client, make_user):
    _, user, h = make_user(phone="0555 111 22 33", email="Ayse@Ornek.com")
    assert user["phone"] == "+905551112233"
    assert user["email"] == "ayse@ornek.com"
    assert client.get("/auth/me", headers=h).json()["name"] == "Test Kişi"
    r = client.post("/auth/login", json={"email": "AYSE@ornek.com", "password": "gizli-sifre-1"})
    assert r.status_code == 200
    assert client.post("/auth/register", json={"name": "X Y", "email": "ayse@ornek.com",
                                               "password": "gizli-sifre-1"}).status_code == 409


def test_invalid_phone_rejected(client):
    r = client.post("/auth/register", json={"name": "Ali Veli", "email": "a@ornek.com",
                                            "password": "gizli-sifre-1", "phone": "12345"})
    assert r.status_code == 422


def test_lockout_after_five_failures(client, make_user):
    make_user(email="kilit@ornek.com")
    for _ in range(5):
        assert client.post("/auth/login", json={"email": "kilit@ornek.com", "password": "yanlis"}).status_code == 401
    r = client.post("/auth/login", json={"email": "kilit@ornek.com", "password": "gizli-sifre-1"})
    assert r.status_code == 429


def test_profile_update_and_password_change(client, make_user):
    token, _, h = make_user(email="profil@ornek.com")
    r = client.patch("/auth/me", headers=h, json={"name": "Yeni Ad", "phone": "+44 20 7946 0000"})
    assert r.json()["phone"] == "+442079460000" and r.json()["name"] == "Yeni Ad"
    assert client.patch("/auth/me", headers=h, json={"clear_phone": True}).json()["phone"] is None
    # ikinci oturum aç, şifre değişince o kapanmalı, mevcut oturum kalmalı
    other = client.post("/auth/login", json={"email": "profil@ornek.com", "password": "gizli-sifre-1"}).json()["token"]
    assert client.post("/auth/password", headers=h, json={"current_password": "yanlis", "new_password": "yeni-sifre-12"}).status_code == 400
    assert client.post("/auth/password", headers=h, json={"current_password": "gizli-sifre-1", "new_password": "yeni-sifre-12"}).status_code == 204
    assert client.get("/auth/me", headers=h).status_code == 200
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401


def test_logout_invalidates_session(client, make_user):
    _, _, h = make_user()
    assert client.post("/auth/logout", headers=h).status_code == 204
    assert client.get("/auth/me", headers=h).status_code == 401


# --------------------------------------------------------------------------- ekipler ve roller


def test_team_visibility_is_member_only(client, make_user):
    _, _, owner = make_user()
    _, _, stranger = make_user()
    r = client.post("/teams", headers=owner, json={"name": "Bilet Operasyon"})
    assert r.status_code == 201 and r.json()["slug"] == "bilet-operasyon" and r.json()["my_role"] == "owner"
    assert client.get("/teams", headers=stranger).json() == []
    for path in ("/teams/bilet-operasyon", "/teams/bilet-operasyon/members", "/teams/bilet-operasyon/shifts",
                 "/teams/bilet-operasyon/oncall"):
        assert client.get(path, headers=stranger).status_code == 404, path
    assert client.get("/teams/olmayan-ekip", headers=stranger).status_code == 404
    assert client.get("/teams").status_code == 401


def test_slug_generation_and_conflict(client, make_user):
    _, _, h = make_user()
    assert client.post("/teams", headers=h, json={"name": "Ödeme Ekibi"}).json()["slug"] == "odeme-ekibi"
    assert client.post("/teams", headers=h, json={"name": "Ödeme Ekibi"}).json()["slug"] == "odeme-ekibi-2"
    assert client.post("/teams", headers=h, json={"name": "X Y", "slug": "odeme-ekibi"}).status_code == 409
    assert client.post("/teams", headers=h, json={"name": "X Y", "slug": "Kötü Slug"}).status_code == 422


def test_roles_and_member_management(client, make_user):
    _, _, owner = make_user()
    _, admin_u, admin = make_user(email="admin@ornek.com")
    _, member_u, member = make_user(email="uye@ornek.com")
    _, other_u, _ = make_user(email="diger@ornek.com")
    client.post("/teams", headers=owner, json={"name": "Ekip", "slug": "ekip"})
    assert client.post("/teams/ekip/members", headers=owner, json={"email": "admin@ornek.com", "role": "admin"}).status_code == 201
    assert client.post("/teams/ekip/members", headers=admin, json={"email": "uye@ornek.com"}).status_code == 201
    assert client.post("/teams/ekip/members", headers=admin, json={"email": "uye@ornek.com"}).status_code == 409
    assert client.post("/teams/ekip/members", headers=admin, json={"email": "yok@ornek.com"}).status_code == 404
    # admin, yönetici rolü veremez; üye hiç ekleyemez
    assert client.post("/teams/ekip/members", headers=admin, json={"email": "diger@ornek.com", "role": "admin"}).status_code == 403
    assert client.post("/teams/ekip/members", headers=member, json={"email": "diger@ornek.com"}).status_code == 403
    # sadece owner rol değiştirir
    assert client.patch(f"/teams/ekip/members/{member_u['id']}", headers=admin, json={"role": "admin"}).status_code == 403
    assert client.patch(f"/teams/ekip/members/{member_u['id']}", headers=owner, json={"role": "admin"}).status_code == 200
    assert client.patch(f"/teams/ekip/members/{member_u['id']}", headers=owner, json={"role": "member"}).status_code == 200
    # üye kendi ayrılabilir, başkasını çıkaramaz
    assert client.delete(f"/teams/ekip/members/{admin_u['id']}", headers=member).status_code == 403
    assert client.delete(f"/teams/ekip/members/{member_u['id']}", headers=member).status_code == 204
    assert client.get("/teams/ekip", headers=member).status_code == 404
    # owner çıkarılamaz, ekibi sadece owner siler
    owner_id = client.get("/auth/me", headers=owner).json()["id"]
    assert client.delete(f"/teams/ekip/members/{owner_id}", headers=admin).status_code == 400
    assert client.delete("/teams/ekip", headers=admin).status_code == 403
    assert client.delete("/teams/ekip", headers=owner).status_code == 204
    assert other_u  # kullanılmadı; sadece kayıtlı olması yeterli


def test_member_list_shows_phone_only_to_members(client, make_user):
    _, _, owner = make_user(phone="+905550000001")
    client.post("/teams", headers=owner, json={"name": "Ekip", "slug": "ekip"})
    ms = client.get("/teams/ekip/members", headers=owner).json()
    assert ms[0]["phone"] == "+905550000001" and ms[0]["role"] == "owner"


# --------------------------------------------------------------------------- vardiyalar


def _team_with_members(client, make_user):
    _, _, owner = make_user(name="Kurucu", phone="+905550000001")
    _, a, _ = make_user(name="Ayşe", phone="+905550000002", email="ayse@ornek.com")
    _, b, bh = make_user(name="Burak", phone=None, email="burak@ornek.com")
    client.post("/teams", headers=owner, json={"name": "Ekip", "slug": "ekip"})
    client.post("/teams/ekip/members", headers=owner, json={"email": "ayse@ornek.com"})
    client.post("/teams/ekip/members", headers=owner, json={"email": "burak@ornek.com"})
    return owner, a, b, bh


def test_shift_rules(client, make_user):
    owner, a, b, bh = _team_with_members(client, make_user)
    s1 = {"user_id": a["id"], "starts_at": iso(hour(-1)), "ends_at": iso(hour(8)), "level": 1}
    r = client.post("/teams/ekip/shifts", headers=owner, json=s1)
    assert r.status_code == 201, r.text
    shift_id = r.json()["id"]
    # çakışma: aynı seviyede reddedilir, yedek seviyede kabul edilir
    clash = {"user_id": b["id"], "starts_at": iso(hour(2)), "ends_at": iso(hour(4)), "level": 1}
    r = client.post("/teams/ekip/shifts", headers=owner, json=clash)
    assert r.status_code == 409 and "Ayşe" in r.json()["detail"]
    assert client.post("/teams/ekip/shifts", headers=owner, json=clash | {"level": 2}).status_code == 201
    # yarı açık aralık: tam bitişte başlayan vardiya çakışmaz
    nxt = {"user_id": b["id"], "starts_at": iso(hour(8)), "ends_at": iso(hour(16)), "level": 1}
    assert client.post("/teams/ekip/shifts", headers=owner, json=nxt).status_code == 201
    # geçersizler
    bad = [
        {"user_id": a["id"], "starts_at": iso(hour(20)), "ends_at": iso(hour(19)), "level": 1},
        {"user_id": a["id"], "starts_at": iso(hour(20)), "ends_at": iso(hour(20) + timedelta(minutes=10)), "level": 1},
        {"user_id": a["id"], "starts_at": iso(hour(20)), "ends_at": iso(hour(20 + 24 * 40)), "level": 1},
        {"user_id": 99999, "starts_at": iso(hour(20)), "ends_at": iso(hour(22)), "level": 1},
    ]
    for body in bad:
        assert client.post("/teams/ekip/shifts", headers=owner, json=body).status_code == 400, body
    assert client.post("/teams/ekip/shifts", headers=owner, json=bad[0] | {"level": 3}).status_code == 422
    # üye vardiya ekleyemez ama görebilir
    assert client.post("/teams/ekip/shifts", headers=bh, json=nxt).status_code == 403
    assert len(client.get("/teams/ekip/shifts", headers=bh).json()) == 3
    # düzenleme: çakışmaya sebep olan değişiklik reddedilir, kendisiyle çakışma sayılmaz
    assert client.patch(f"/teams/ekip/shifts/{shift_id}", headers=owner, json={"ends_at": iso(hour(10))}).status_code == 409
    r = client.patch(f"/teams/ekip/shifts/{shift_id}", headers=owner, json={"starts_at": iso(hour(-2)), "note": "devir"})
    assert r.status_code == 200 and r.json()["note"] == "devir"
    assert client.get(f"/teams/ekip/shifts/{shift_id}", headers=bh).json()["person"]["name"] == "Ayşe"
    assert client.get("/teams/ekip/shifts/99999", headers=bh).status_code == 404
    # gelecek vardiyası olan üye ekipten çıkarılamaz
    assert client.delete(f"/teams/ekip/members/{a['id']}", headers=owner).status_code == 409
    assert client.delete(f"/teams/ekip/shifts/{shift_id}", headers=owner).status_code == 204
    assert client.delete(f"/teams/ekip/members/{a['id']}", headers=owner).status_code == 204


def test_naive_time_uses_team_timezone(client, make_user):
    owner, a, _, _ = _team_with_members(client, make_user)
    r = client.post("/teams/ekip/shifts", headers=owner,
                    json={"user_id": a["id"], "starts_at": "2030-01-01T09:00:00", "ends_at": "2030-01-01T18:00:00"})
    assert r.status_code == 201
    assert r.json()["starts_at"].startswith("2030-01-01T06:00:00")  # İstanbul UTC+3


def test_oncall_and_gaps(client, make_user):
    owner, a, b, _ = _team_with_members(client, make_user)
    client.post("/teams/ekip/shifts", headers=owner, json={"user_id": a["id"], "starts_at": iso(hour(-1)), "ends_at": iso(hour(3))})
    client.post("/teams/ekip/shifts", headers=owner, json={"user_id": b["id"], "starts_at": iso(hour(-1)), "ends_at": iso(hour(3)), "level": 2})
    client.post("/teams/ekip/shifts", headers=owner, json={"user_id": b["id"], "starts_at": iso(hour(5)), "ends_at": iso(hour(9))})
    oc = client.get("/teams/ekip/oncall", headers=owner).json()
    assert oc["primary"]["person"]["name"] == "Ayşe" and oc["secondary"]["person"]["name"] == "Burak"
    assert oc["upcoming"][0]["person"]["name"] == "Burak"
    gaps = client.get("/teams/ekip/gaps", headers=owner,
                      params={"start": iso(hour(0)), "end": iso(hour(10))}).json()
    assert [(g["starts_at"][:13], g["ends_at"][:13]) for g in gaps] == [
        (iso(hour(3))[:13], iso(hour(5))[:13]), (iso(hour(9))[:13], iso(hour(10))[:13])]


# --------------------------------------------------------------------------- entegrasyon


def test_integration_tokens(client, make_user):
    owner, a, b, bh = _team_with_members(client, make_user)
    # Ayşe birincil ama telefonu yok sayılsın diye: Burak birincil (telefonsuz), Ayşe yedek
    client.post("/teams/ekip/shifts", headers=owner, json={"user_id": b["id"], "starts_at": iso(hour(-1)), "ends_at": iso(hour(3))})
    client.post("/teams/ekip/shifts", headers=owner, json={"user_id": a["id"], "starts_at": iso(hour(-1)), "ends_at": iso(hour(3)), "level": 2})
    # sadece yönetici anahtar oluşturur
    assert client.post("/teams/ekip/tokens", headers=bh, json={"name": "n8n"}).status_code == 403
    r = client.post("/teams/ekip/tokens", headers=owner, json={"name": "n8n alarm"})
    assert r.status_code == 201
    token, token_id = r.json()["token"], r.json()["id"]
    assert token.startswith("pl_") and r.json()["prefix"] == token[:7]
    assert "token" not in client.get("/teams/ekip/tokens", headers=owner).json()[0]
    # iki başlık biçimi de çalışır
    for h in ({"Authorization": f"Bearer {token}"}, {"X-Api-Key": token}):
        oc = client.get("/api/v1/oncall", headers=h).json()
        assert oc["team"]["slug"] == "ekip"
        assert oc["primary"]["person"]["name"] == "Burak"
        # birincilin telefonu yok -> aranacak kişi yedek
        assert oc["call_name"] == "Ayşe" and oc["call_phone"] == "+905550000002"
    assert len(client.get("/api/v1/shifts", headers={"X-Api-Key": token}).json()["shifts"]) == 2
    assert client.get("/api/v1/gaps", headers={"X-Api-Key": token}).status_code == 200
    # belirli bir an: vardiya yok
    later = client.get("/api/v1/oncall", headers={"X-Api-Key": token}, params={"at": iso(hour(48))}).json()
    assert later["primary"] is None and later["call_phone"] is None
    # web oturum anahtarı entegrasyon API'sinde, entegrasyon anahtarı web API'sinde çalışmaz
    assert client.get("/api/v1/oncall", headers=owner).status_code == 401
    assert client.get("/teams", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.get("/api/v1/oncall").status_code == 401
    assert client.get("/api/v1/oncall", headers={"X-Api-Key": "pl_" + "x" * 40}).status_code == 401
    # iptal edilen anahtar hemen geçersiz
    assert client.delete(f"/teams/ekip/tokens/{token_id}", headers=owner).status_code == 204
    assert client.get("/api/v1/oncall", headers={"X-Api-Key": token}).status_code == 401
    assert client.get("/teams/ekip/tokens", headers=owner).json()[0]["revoked"] is True


def test_token_is_scoped_to_its_team(client, make_user):
    _, _, h1 = make_user()
    _, _, h2 = make_user()
    client.post("/teams", headers=h1, json={"name": "Bir", "slug": "bir"})
    client.post("/teams", headers=h2, json={"name": "İki", "slug": "iki"})
    t1 = client.post("/teams/bir/tokens", headers=h1, json={"name": "x1"}).json()["token"]
    assert client.get("/api/v1/oncall", headers={"X-Api-Key": t1}).json()["team"]["slug"] == "bir"
    # başka ekibin anahtar listesine/iptaline erişilemez
    assert client.get("/teams/bir/tokens", headers=h2).status_code == 404


# --------------------------------------------------------------------------- takım lideri


def test_team_leader(client, make_user):
    owner, a, b, bh = _team_with_members(client, make_user)  # Ayşe telefonlu, Burak telefonsuz
    _, outsider, _ = make_user(email="disari@ornek.com")
    assert client.get("/teams/ekip", headers=owner).json()["leader"] is None
    # sadece yönetici atar; lider ekip üyesi olmalı
    assert client.patch("/teams/ekip", headers=bh, json={"leader_user_id": a["id"]}).status_code == 403
    assert client.patch("/teams/ekip", headers=owner, json={"leader_user_id": outsider["id"]}).status_code == 400
    r = client.patch("/teams/ekip", headers=owner, json={"leader_user_id": a["id"]})
    assert r.status_code == 200 and r.json()["leader"]["name"] == "Ayşe"
    assert client.get("/teams", headers=bh).json()[0]["leader"]["phone"] == "+905550000002"
    # entegrasyon: lider döner; nöbetçi yokken aranacak kişi lider
    token = client.post("/teams/ekip/tokens", headers=owner, json={"name": "n8n"}).json()["token"]
    oc = client.get("/api/v1/oncall", headers={"X-Api-Key": token}).json()
    assert oc["primary"] is None and oc["leader"]["name"] == "Ayşe"
    assert oc["call_name"] == "Ayşe" and oc["call_phone"] == "+905550000002"
    # nöbetçi varsa (telefonlu) aranacak kişi nöbetçidir, lider yine listede
    client.post("/teams/ekip/shifts", headers=owner, json={"user_id": owner_id(client, owner), "starts_at": iso(hour(-1)), "ends_at": iso(hour(3))})
    oc = client.get("/api/v1/oncall", headers={"X-Api-Key": token}).json()
    assert oc["call_name"] == "Kurucu" and oc["leader"]["name"] == "Ayşe"
    # lider ekipten ayrılınca liderlik boşalır
    assert client.delete(f"/teams/ekip/members/{a['id']}", headers=owner).status_code == 204
    assert client.get("/teams/ekip", headers=owner).json()["leader"] is None
    # liderliği kaldırma
    client.patch("/teams/ekip", headers=owner, json={"leader_user_id": b["id"]})
    assert client.patch("/teams/ekip", headers=owner, json={"clear_leader": True}).json()["leader"] is None


def owner_id(client, headers) -> int:
    return client.get("/auth/me", headers=headers).json()["id"]
