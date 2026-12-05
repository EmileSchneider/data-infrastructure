import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import yfinance as yf

from repository import LatestEntry

OCC_RE = re.compile(r"^([A-Z]+)\d{6}[CP]\d{8}$")
EUROPEAN_ROOTS = {"SPX", "SPXW", "NDX", "RUT", "VIX"}

TENOR_MAP = {
    "1 Mo": 1,
    "2 Mo": 2,
    "3 Mo": 3,
    "4 Mo": 4,
    "6 Mo": 6,
    "1 Yr": 12,
    "2 Yr": 24,
    "3 Yr": 36,
    "5 Yr": 60,
    "7 Yr": 84,
    "10 Yr": 120,
    "20 Yr": 240,
    "30 Yr": 360,
}


@dataclass
class EquityHistory:
    ohlcv: list[tuple]
    dividends: list[tuple]
    splits: list[tuple]


def _extract_equity_history(symbol: str, hist: pd.DataFrame) -> EquityHistory:
    df = hist.reset_index().copy()
    df["Date"] = pd.to_datetime(df["Date"]).dt.date

    if "Stock Splits" in df.columns:
        df = df.rename(columns={"Stock Splits": "StockSplits"})

    has_dividends = "Dividends" in df.columns
    has_splits = "StockSplits" in df.columns

    ohlcv_rows = []
    div_rows = []
    split_rows = []

    for r in df.itertuples(index=False):
        if pd.notna(r.Close):
            ohlcv_rows.append((
                symbol,
                r.Date,
                float(r.Open) if pd.notna(r.Open) else None,
                float(r.High) if pd.notna(r.High) else None,
                float(r.Low) if pd.notna(r.Low) else None,
                float(r.Close),
                int(r.Volume) if pd.notna(r.Volume) else None,
            ))

        if has_dividends and pd.notna(r.Dividends) and r.Dividends > 0:
            div_rows.append((symbol, r.Date, float(r.Dividends)))

        if has_splits and pd.notna(r.StockSplits) and r.StockSplits > 0 and r.StockSplits != 1.0:
            split_rows.append((symbol, r.Date, float(r.StockSplits)))

    return EquityHistory(ohlcv=ohlcv_rows, dividends=div_rows, splits=split_rows)


def get_daily_history(symbol: str, period: str = "max") -> EquityHistory:
    ticker = yf.Ticker(symbol)

    history = ticker.history(
        period=period,
        interval="1d",
        auto_adjust=False,
        actions=True,
        rounding=False,
    )

    if history.empty:
        raise ValueError(f"No historical data for {symbol}")

    return _extract_equity_history(symbol, history)


def get_missing_daily(entry: LatestEntry) -> EquityHistory | None:
    if entry.latest_entry is None:
        return get_daily_history(entry.ticker)

    start_date = entry.latest_entry + timedelta(days=1)

    if start_date > date.today():
        print(f"Already have the full history for {entry.ticker}")
        return None

    ticker = yf.Ticker(entry.ticker)
    df = ticker.history(
        start=start_date.isoformat(),
        interval="1d",
        auto_adjust=False,
        actions=True,
        rounding=False,
    )

    if df.empty:
        print(f"No new history found for {entry.ticker}")
        return None

    return _extract_equity_history(entry.ticker, df)


def extract_root(symbol: str, fallback: str) -> str:
    m = OCC_RE.match(symbol)
    return m.group(1) if m else fallback.lstrip("^")


def get_option_chain(ticker: str) -> tuple[date, list[tuple]]:
    tk = yf.Ticker(ticker)
    snapshot_date = datetime.now(ZoneInfo("America/New_York")).date()
    rows: list[tuple] = []

    for exp in tk.options:
        chain = tk.option_chain(exp)
        for opt_type, df in (("C", chain.calls), ("P", chain.puts)):
            for r in df.itertuples(index=False):
                root = extract_root(r.contractSymbol, ticker)
                style = "E" if root in EUROPEAN_ROOTS else "A"
                last_trade = (
                    pd.Timestamp(r.lastTradeDate).tz_convert("UTC").tz_localize(None).to_pydatetime()
                    if pd.notna(r.lastTradeDate)
                    else None
                )
                rows.append((
                    r.contractSymbol,
                    root,
                    ticker,
                    exp,
                    opt_type,
                    style,
                    float(r.strike),
                    float(r.lastPrice) if pd.notna(r.lastPrice) else None,
                    float(r.bid) if pd.notna(r.bid) else None,
                    float(r.ask) if pd.notna(r.ask) else None,
                    int(r.volume) if pd.notna(r.volume) else None,
                    int(r.openInterest) if pd.notna(r.openInterest) else None,
                    last_trade,
                ))

    return snapshot_date, rows


def get_ust_yield_curve(year: int) -> list[tuple]:
    url = (
        "https://home.treasury.gov/resource-center/data-chart-center/"
        "interest-rates/daily-treasury-rates.csv/"
        f"{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv"
    )
    resp = httpx.get(url, timeout=30.0, follow_redirects=True)
    resp.raise_for_status()

    df = pd.read_csv(io.StringIO(resp.text))
    df["Date"] = pd.to_datetime(df["Date"]).dt.date

    rows: list[tuple] = []
    for _, r in df.iterrows():
        for col, months in TENOR_MAP.items():
            if col in df.columns and pd.notna(r[col]):
                rows.append(("UST", r["Date"], months, round(float(r[col]) / 100.0, 6)))

    return rows