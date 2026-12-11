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

## Arıza süreçleri ve kriz hattı

Ekip üyeleri arıza açar (elle ya da bir alarmdan), katılımcı ekler ve onları **SERA ile kriz hattına** çağırır:
SERA her kişiyi telefonla arar, arızayı anlatır, kabul edeni ortak telefon konferansına bağlar ve sonucu
(katıldı, ayrıldı, katılamıyor, ulaşılamadı) `POST /api/v1/incident-callbacks/{anahtar}` adresine bildirir.
Anahtar her arama için ayrı üretilir; veritabanında yalnızca özeti durur.

Kriz hattı için üç ortam değişkeni gerekir (biri boşsa arıza kaydı yine çalışır, çağırma düğmeleri kapanır):

| Değişken | Değer |
|---|---|
| `SERA_URL` | `https://sera.semihcetinkaya.tech` |
| `SERA_API_TOKEN` | SERA'nın `SERA_API_TOKEN` değeri |
| `PUBLIC_API_URL` | Bu API'nin dış adresi, ör. `https://purpleline-api.semihcetinkaya.tech` (SERA bildirimleri buraya gönderir) |
| `SERA_AGENT_ID` | Kriz hattı aramasını yapacak SERA agent'ının ID'si (SERA paneli → Agentlar) |
| `SERA_KANAL_ID` | Aramanın yapılacağı SERA telefon kanalının ID'si (SERA paneli → Kanallar) |

## Purpleline MCP (yapay zekâ / sesli asistan)

API ile aynı sunucuda `/mcp` adresinde (Streamable HTTP). Kimlik: ekibin entegrasyon anahtarı
(`Authorization: Bearer pl_...`); araçlar yalnızca o ekibin verisini görür, telefon numaralarını asla söylemez.

| Araç | İzin | Ne yapar |
|---|---|---|
| `nobetci_kim`, `nobet_takvimi`, `nobet_bosluklari`, `ekip_uyeleri` | okuma | Nöbet bilgisi |
| `son_alarmlar`, `arizalar`, `ariza_detayi` | okuma | Alarm geçmişi ve arızalar |
| `nobet_devret`, `nobet_ekle` | nöbet yönetebilir | Nöbeti başkasına devret (süren vardiya bölünür), yeni vardiya |
| `ariza_ac`, `ariza_durumu_degistir`, `arizaya_kisi_ekle`, `arizaya_not_ekle` | arıza yönetebilir | Arıza süreçleri |
| `kriz_hattina_cagir`, `kisiyi_ara` | arıza yönetebilir | SERA ile kriz hattına çağırma / mesaj iletme araması |

Değişiklik yapan araçlar önce `onaylandi=false` ile ne yapılacağını söyler; istemci kullanıcıdan onay alınca
`onaylandi=true` ile tekrar çağırır. Her değişiklik "MCP · <anahtar adı>" olarak kayda geçer. İzinler
Purpleline > Entegrasyon'da anahtar başına açılır (varsayılan: sadece okuma).

## Şifre sıfırlama (sunucuda)

Coolify > purpleline-api > Terminal:

```bash
python -m purpleline_api.yonetim sifre-sifirla --eposta ad@ornek.com
```

Yeni şifre görünmeden iki kez sorulur; hesap kilidi kaldırılır, açık oturumlar kapatılır.

## Testler

Testler gerçek bir PostgreSQL veritabanı ister (`TEST_DATABASE_URL`, adı `_test` ile bitmeli;
testler tabloları silip yeniden oluşturur).

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://...@localhost:5433/purpleline_test"
uv run pytest
```
