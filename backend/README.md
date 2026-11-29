# Purpleline API

Uygulama yönetim ekipleri için nöbet (on-call) platformunun backend'i (FastAPI + PostgreSQL).

## Yerelde çalıştırma

1. SSH tünelini açın (sunucudaki `purpleline_dev` veritabanına 5433 portundan erişim).
2. `.env.example` dosyasını `.env` adıyla kopyalayıp `DATABASE_URL` değerini yazın.
3. Tabloları oluşturun ve API'yi başlatın:

```powershell
uv run alembic upgrade head
uv run fastapi dev src/purpleline_api/main.py
```

Belgeler: http://127.0.0.1:8000/docs

## Entegrasyon API'si (n8n, sesli agent)

Ekip yöneticisi web arayüzünden bir **entegrasyon anahtarı** (`pl_...`) oluşturur. Anahtar tek bir
ekibe bağlıdır ve sadece okur.

```
GET /api/v1/oncall              şu anki birincil/yedek nöbetçi + aranacak numara (call_phone)
GET /api/v1/oncall?at=2026-12-01T03:00:00+03:00
GET /api/v1/shifts?start=...&end=...
GET /api/v1/gaps                nöbetçisi olmayan aralıklar
```

Başlık: `Authorization: Bearer pl_...` ya da `X-Api-Key: pl_...`

## Testler

Testler gerçek bir PostgreSQL veritabanı ister (`TEST_DATABASE_URL`, adı `_test` ile bitmeli;
testler tabloları silip yeniden oluşturur).

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://...@localhost:5433/purpleline_test"
uv run pytest
```
