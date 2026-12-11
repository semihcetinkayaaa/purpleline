"""Uygulama ayarları.

Değerler ortam değişkenlerinden ya da backend/.env dosyasından okunur.
.env dosyası Git'e yüklenmez; örnek için .env.example dosyasına bakın.
"""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Örnek: postgresql+psycopg://kullanici:sifre@localhost:5433/purpleline_dev
    # Coolify'ın verdiği "postgres://..." biçimi de kabul edilir (aşağıda düzeltilir).
    database_url: str

    # Frontend'in API'ye tarayıcıdan erişebileceği adresler (virgülle ayrılmış).
    # Frontend API'yi sunucu tarafından çağırdığı için normalde gerekmez.
    cors_origins: str = "http://localhost:3000"

    # Ekip saat dilimi belirtilmezse kullanılacak varsayılan
    default_timezone: str = "Europe/Istanbul"

    # Arıza süreçleri: kriz hattı (SERA). Üçü de doluysa katılımcılar SERA ile telefonla çağrılır.
    sera_url: str = ""  # ör. https://sera.semihcetinkaya.tech
    sera_api_token: str = ""  # SERA'nın SERA_API_TOKEN değeri
    # Kriz hattı aramasını yapacak SERA agent'ı ve telefon kanalı (SERA paneli: Agentlar / Kanallar, # ile)
    sera_agent_id: int | None = None
    sera_kanal_id: int | None = None
    # Bu API'nin dışarıdan erişilen adresi: SERA katılım durumunu buraya bildirir
    public_api_url: str = ""  # ör. https://purpleline-api.semihcetinkaya.tech

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, v: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
