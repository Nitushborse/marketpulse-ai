from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]

INITIAL_COMPANIES: dict[str, str] = {
    "TCS": "532540",
    "INFY": "500209",
    "RELIANCE": "500325",
    "HDFCBANK": "500180",
    "SUNPHARMA": "524715",
    "MARUTI": "532500",
    "BHARTIARTL": "532454",
    "HINDUNILVR": "500696",
    "LT": "500510",
    "ICICIBANK": "532174",
}

SCRIP_TO_SYMBOL: dict[str, str] = {
    scrip: symbol for symbol, scrip in INITIAL_COMPANIES.items()
}

COMPANY_SECTORS: dict[str, str] = {
    "TCS": "IT Services",
    "INFY": "IT Services",
    "RELIANCE": "Conglomerate",
    "HDFCBANK": "Banking",
    "SUNPHARMA": "Pharmaceuticals",
    "MARUTI": "Automobiles",
    "BHARTIARTL": "Telecom",
    "HINDUNILVR": "FMCG",
    "LT": "Infrastructure",
    "ICICIBANK": "Banking",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App & Database
    APP_NAME: str = "MarketPulse AI"
    DEBUG: bool = Field(default=False, alias="DEBUG")
    DATABASE_URL: str = Field(..., alias="DATABASE_URL")
    CORS_ORIGINS: str = Field(default="", alias="CORS_ORIGINS")

    # NSE URLs (loaded from .env)
    NSE_HOME_URL: str = Field(..., alias="NSE_HOME_URL")
    NSE_API_URL: str = Field(..., alias="NSE_API_URL")
    NSE_REFERER: str = Field(..., alias="NSE_REFERER")

    # BSE URLs (loaded from .env)
    BSE_ORIGIN: str = Field(..., alias="BSE_ORIGIN")
    BSE_REFERER: str = Field(..., alias="BSE_REFERER")
    BSE_HOME_URL: str = Field(..., alias="BSE_HOME_URL")
    BSE_API_URL: str = Field(..., alias="BSE_API_URL")
    BSE_ATTACHMENT_URL: str = Field(..., alias="BSE_ATTACHMENT_URL")

    # Unified data/ directory layout
    DATA_DIR: Path = PROJECT_ROOT / "data"
    DOCUMENTS_DIR: Path = PROJECT_ROOT / "data" / "documents"
    NSE_DOCUMENTS_DIR: Path = PROJECT_ROOT / "data" / "documents" / "nse"
    BSE_DOCUMENTS_DIR: Path = PROJECT_ROOT / "data" / "documents" / "bse"
    TRANSCRIPTS_DIR: Path = PROJECT_ROOT / "data" / "transcripts"
    EXTRACTED_DIR: Path = PROJECT_ROOT / "data" / "extracted"
    SUMMARIES_DIR: Path = PROJECT_ROOT / "data" / "summaries"
    MANIFEST_PATH: Path = PROJECT_ROOT / "data" / "transcripts" / "manifest.jsonl"

    # LLM Provider
    LLM_API_KEY: str = Field(default="", alias="LLM_API_KEY")
    LLM_BASE_URL: str = Field(..., alias="LLM_BASE_URL")
    LLM_MODEL: str = Field(default="gemini-2.5-flash-lite", alias="LLM_MODEL")
    LLM_TIMEOUT_SECONDS: float = 120.0
    LLM_MAX_RETRIES: int = 3
    CHUNK_SIZE_CHARS: int = 35000
    CHUNK_OVERLAP_CHARS: int = 1000

    # Real-time Watcher
    WATCH_MODE: str = Field(default="watchlist", alias="WATCH_MODE")
    WATCH_LOOKBACK_DAYS: int = Field(default=7, alias="WATCH_LOOKBACK_DAYS")
    MAX_NEW_PER_CYCLE: int = Field(default=5, alias="MAX_NEW_PER_CYCLE")
    POLL_INTERVAL_SECONDS: int = Field(default=600, alias="POLL_INTERVAL_SECONDS")

    @property
    def cors_origins_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.CORS_ORIGINS.split(",")
            if origin.strip()
        ]

    def ensure_data_dirs(self) -> None:
        for directory in (
            self.DATA_DIR,
            self.DOCUMENTS_DIR,
            self.NSE_DOCUMENTS_DIR,
            self.BSE_DOCUMENTS_DIR,
            self.TRANSCRIPTS_DIR,
            self.EXTRACTED_DIR,
            self.SUMMARIES_DIR,
        ):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    cfg = Settings()
    cfg.ensure_data_dirs()
    return cfg


settings = get_settings()