from pathlib import Path
import os

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    """Merkezi uygulama yapılandırması (.env tabanlı)."""

    PROJECT_NAME: str = "SpotFinder – Kampüs ve Belediye Çalışma Alanı Platformu"
    PROJECT_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "spotfinder_dev_secret_key")
    ALGORITHM: str = os.getenv("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(
        os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
    )
    ALLOWED_EMAIL_DOMAIN_SUFFIX: str = ".edu.tr"

    def validate(self) -> None:
        if not self.DATABASE_URL:
            raise RuntimeError(
                "DATABASE_URL ortam değişkeni bulunamadı. Lütfen .env dosyasını kontrol edin."
            )


settings = Settings()
settings.validate()
