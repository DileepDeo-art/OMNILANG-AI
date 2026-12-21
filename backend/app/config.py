
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    APP_NAME: str = "OMNILANG AI Backend"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    DATABASE_URL: str = f"sqlite:///{(BACKEND_DIR / 'omnilang.db').as_posix()}"

    JWT_SECRET_KEY: str = "omnilang-dev-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "https://omnilang-ai.vercel.app"
    )

    TRANSLATION_PROVIDER: str = "argos"
    TRANSLATION_TIMEOUT_SECONDS: int = 20
    MAX_TRANSLATION_CHARS: int = 25000

    # Argos Translate (Local Open-Source Neural Translation)
    ARGOS_PACKAGES_DIR: str = ""
    ARGOS_MAX_LOADED_MODELS: int = 3
    ARGOS_INSTALL_PAIRS: str = "en-hi,hi-en,en-ja,ja-en,en-fr,fr-en,en-de,de-en,en-es,es-en,en-zh,zh-en"

    REDIS_URL: str = ""
    TRANSLATION_CACHE_TTL_SECONDS: int = 3600
    TRANSLATION_MEMORY_CACHE_MAX_ENTRIES: int = 1000
    REDIS_SOCKET_TIMEOUT_SECONDS: float = 0.5

    HTTP_MAX_CONNECTIONS: int = 100
    HTTP_MAX_KEEPALIVE_CONNECTIONS: int = 20

    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"

    GOOGLE_TRANSLATE_API_KEY: str = ""

    DEEPL_API_KEY: str = ""
    DEEPL_API_URL: str = "https://api-free.deepl.com/v2/translate"

    LIBRETRANSLATE_URL: str = ""
    LIBRETRANSLATE_API_KEY: str = ""

    OCR_PROVIDER: str = "auto"
    TESSERACT_CMD: str = ""
    OCR_SPACE_API_KEY: str = ""
    MAX_UPLOAD_SIZE_MB: int = 10

    # Voice Translation (STT & TTS)
    STT_PROVIDER: str = "faster_whisper"
    STT_API_KEY: str = ""
    STT_BASE_URL: str = ""
    STT_MODEL: str = "whisper-1"

    # Faster-Whisper Local Configuration
    STT_MODEL_SIZE: str = "base"
    STT_DEVICE: str = "cpu"
    STT_COMPUTE_TYPE: str = "int8"
    STT_BEAM_SIZE: int = 5

    TTS_PROVIDER: str = "edge"
    TTS_API_KEY: str = ""
    TTS_BASE_URL: str = ""
    TTS_MODEL: str = "tts-1"

    VOICE_TIMEOUT_SECONDS: int = 30
    MAX_AUDIO_UPLOAD_MB: int = 15
    MAX_RECORDING_DURATION_SECONDS: int = 180
    TEMP_AUDIO_DIR: str = ""
    VOICE_RATE_LIMIT_PER_MINUTE: int = 30

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> List[str]:
        return [
            origin.strip()
            for origin in self.CORS_ORIGINS.split(",")
            if origin.strip()
        ]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def max_audio_upload_bytes(self) -> int:
        return self.MAX_AUDIO_UPLOAD_MB * 1024 * 1024

    @staticmethod
    def _clean_secret(value: str) -> str:
        cleaned = (value or "").strip()
        if (cleaned.startswith('"') and cleaned.endswith('"')) or (
            cleaned.startswith("'") and cleaned.endswith("'")
        ):
            cleaned = cleaned[1:-1].strip()
        lowered = cleaned.lower()
        if (
            not cleaned
            or lowered
            in {
                "your-api-key",
                "your_api_key",
                "your-openai-api-key",
                "replace-with-your-api-key",
                "changeme",
            }
            or lowered.startswith(("your-", "your_", "replace-with", "<your"))
        ):
            return ""
        return cleaned

    @property
    def effective_stt_api_key(self) -> str:
        return self._clean_secret(self.STT_API_KEY) or self._clean_secret(
            self.OPENAI_API_KEY
        )

    @property
    def stt_api_key_source(self) -> str:
        if self._clean_secret(self.STT_API_KEY):
            return "STT_API_KEY"
        if self._clean_secret(self.OPENAI_API_KEY):
            return "OPENAI_API_KEY"
        return "none"

    @property
    def effective_stt_base_url(self) -> str:
        return self.STT_BASE_URL.strip() or self.OPENAI_BASE_URL.strip()

    @property
    def effective_tts_api_key(self) -> str:
        return self._clean_secret(self.TTS_API_KEY) or self._clean_secret(
            self.OPENAI_API_KEY
        )

    @property
    def effective_tts_base_url(self) -> str:
        return self.TTS_BASE_URL.strip() or self.OPENAI_BASE_URL.strip()


def _env_file_cache_key() -> tuple[int, int] | None:
    try:
        st = ENV_FILE.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


@lru_cache(maxsize=2)
def _cached_settings(_cache_key: tuple[int, int] | None) -> Settings:
    return Settings()


def get_settings() -> Settings:
    return _cached_settings(_env_file_cache_key())


get_settings.cache_clear = _cached_settings.cache_clear
