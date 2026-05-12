from pydantic_settings import BaseSettings
from typing import List

TICKERS: list[str] = ["NVDA", "AMD", "TSM", "TSLA", "PLTR", "AMZN", "NFLX", "XOM", "CVX", "JPM", "GS", "COIN"]


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str

    # Claude API
    ANTHROPIC_API_KEY: str
    GEMINI_API_KEY: str

    # Stock data
    FINNHUB_API_KEY: str

    # Email
    EMAIL_HOST: str = "smtp.gmail.com"
    EMAIL_PORT: int = 587
    EMAIL_USERNAME: str
    EMAIL_PASSWORD: str
    EMAIL_FROM: str
    EMAIL_TO: str

    # App
    APP_ENV: str = "development"
    SECRET_KEY: str = "change-me"

    # Watchlist
    WATCHLIST: str

    @property
    def watchlist(self) -> List[str]:
        return [s.strip().upper() for s in self.WATCHLIST.split(",") if s.strip()]

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
