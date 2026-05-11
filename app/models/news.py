from datetime import datetime
from typing import Any, Optional

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class NewsArticle(Base):
    """
    Fetched news articles.
    Maps to the news_articles table in Neon.
    """

    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text)
    source: Mapped[Optional[str]] = mapped_column(String)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    fetched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, default=func.now()
    )
    is_analyzed: Mapped[bool] = mapped_column(default=False)

    # One article can have multiple sentiment records (one per ticker)
    sentiments: Mapped[list["NewsSentiment"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<NewsArticle id={self.id} title={self.title[:40]!r}>"


class NewsSentiment(Base):
    """
    Claude sentiment analysis result for a specific ticker and news article.
    Maps to the news_sentiment table in Neon.
    """

    __tablename__ = "news_sentiment"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    news_id: Mapped[int] = mapped_column(
        ForeignKey("news_articles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ticker: Mapped[str] = mapped_column(String, nullable=False, index=True)
    sentiment_score: Mapped[Optional[float]] = mapped_column(Numeric)
    key_points: Mapped[Optional[Any]] = mapped_column(JSONB)  # Key insights from Claude analysis
    analyzed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, default=func.now()
    )

    article: Mapped["NewsArticle"] = relationship(back_populates="sentiments")

    def __repr__(self) -> str:
        return f"<NewsSentiment news_id={self.news_id} ticker={self.ticker} score={self.sentiment_score}>"
