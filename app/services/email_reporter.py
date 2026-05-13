import aiosmtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, timezone
from collections import Counter

from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.trade import TradeSignal


HTML_TEMPLATE = """\
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body {{ font-family: monospace; font-size: 14px; color: #222; padding: 24px; }}
  h2 {{ font-size: 16px; }}
  table {{ border-collapse: collapse; margin-top: 12px; }}
  th, td {{ border: 1px solid #999; padding: 6px 16px; text-align: left; }}
  th {{ background: #f0f0f0; }}
</style>
</head>
<body>
<h2>Trading Report</h2>
<p>Analysis Time: {analysis_time}</p>

<h3>Summary</h3>
<table>
  <tr><th>Signal</th><th>Count</th></tr>
  <tr><td>LONG</td><td>{long_count}</td></tr>
  <tr><td>SHORT</td><td>{short_count}</td></tr>
  <tr><td>NEUTRAL</td><td>{neutral_count}</td></tr>
</table>

<h3>Details</h3>
<table>
  <tr><th>Ticker</th><th>Signal</th></tr>
  {detail_rows}
</table>
</body>
</html>
"""


def _build_html(signals: list[TradeSignal], analysis_time: str) -> str:
    counts = Counter(s.direction for s in signals)
    rows = "\n  ".join(
        f"<tr><td>{s.ticker}</td><td>{s.direction}</td></tr>"
        for s in sorted(signals, key=lambda x: x.ticker)
    )
    return HTML_TEMPLATE.format(
        analysis_time=analysis_time,
        long_count=counts.get("LONG", 0),
        short_count=counts.get("SHORT", 0),
        neutral_count=counts.get("NEUTRAL", 0),
        detail_rows=rows,
    )


async def _fetch_latest_signals(db: AsyncSession) -> list[TradeSignal]:
    """Fetch the most recent signal per ticker from trade_signals."""
    subq = (
        select(TradeSignal.ticker, TradeSignal.created_at)
        .distinct(TradeSignal.ticker)
        .order_by(TradeSignal.ticker, desc(TradeSignal.created_at))
        .subquery()
    )
    result = await db.execute(
        select(TradeSignal).join(
            subq,
            (TradeSignal.ticker == subq.c.ticker)
            & (TradeSignal.created_at == subq.c.created_at),
        )
    )
    return list(result.scalars().all())


async def send_trading_report(db: AsyncSession) -> None:
    signals = await _fetch_latest_signals(db)
    if not signals:
        return

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    html = _build_html(signals, now)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Trading Report — {now}"
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = settings.EMAIL_TO
    msg.attach(MIMEText(html, "html"))

    await aiosmtplib.send(
        msg,
        hostname=settings.EMAIL_HOST,
        port=settings.EMAIL_PORT,
        username=settings.EMAIL_USERNAME,
        password=settings.EMAIL_PASSWORD,
        start_tls=True,
    )
