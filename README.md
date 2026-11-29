# Purpleline

Uygulama yönetim ekipleri için nöbet (on-call) platformu.

- Ekipler, üyeler ve roller (kurucu, yönetici, üye). Herkes sadece üyesi olduğu ekipleri görür.
- Elle girilen nöbet vardiyaları: birincil ve yedek nöbetçi, çakışma kontrolü, boş kalan saatler.
- Entegrasyon API'si: n8n alarm akışı ve sesli agent "şu an kim nöbetçi, hangi numarayı arayayım"
  bilgisini ekibe özel, sadece okuma yetkili anahtarla alır.

| Klasör | İçerik |
|---|---|
| `backend/` | FastAPI + PostgreSQL (ayrıntılar `backend/README.md`) |
| `frontend/` | Next.js web arayüzü |
