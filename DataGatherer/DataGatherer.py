from datetime import date

import typer

import repository
from fred_loader import FredLoader
from market_data import (
    get_daily_history,
    get_missing_daily,
    get_option_chain,
    get_ust_yield_curve,
)

app = typer.Typer()
macro_app = typer.Typer(help="Manage and ingest FRED macroeconomic series.")
app.add_typer(macro_app, name="macro")


@app.command("add")
def insert_and_populate(
    ticker: str,
    name: str,
    asset_class: str = typer.Option("Equity", "--asset-class", "-a"),
):
    symbol = repository.Symbol(ticker=ticker, name=name, asset_class=asset_class)

    repository.insert_new_symbol(symbol)
    history = get_daily_history(ticker)

    repository.upsert_equity_data(history.ohlcv, history.dividends, history.splits)
    print(
        f"Upserted {len(history.ohlcv):,} OHLCV, "
        f"{len(history.dividends):,} dividends, "
        f"{len(history.splits):,} splits for {ticker}."
    )


@app.command("equities")
def update_equities(full_update: bool = False):
    update_existing(full_update=full_update)


@app.command("options")
def ingest_options(tickers: list[str]):
    for ticker in tickers:
        print(f"Fetching option chain for {ticker}...")
        snapshot_date, rows = get_option_chain(ticker)
        if not rows:
            print(f"No option contracts found for {ticker}.")
            continue
        repository.upsert_option_chain(snapshot_date, rows)
        print(f"Upserted {len(rows):,} option quotes for {ticker} ({snapshot_date}).")


@app.command("yields")
def ingest_yields(year: int = date.today().year):
    print(f"Fetching UST yield curve for {year}...")
    rows = get_ust_yield_curve(year)
    if not rows:
        print(f"No yield curve observations found for {year}.")
        return
    repository.upsert_yield_curve(rows)
    print(f"Upserted {len(rows):,} yield curve observations for {year}.")



@macro_app.command("add")
def add_macro_series(
    series_code: str,
    external_id: str,
    category: str = typer.Option(..., "--category", "-c"),
    lead_lag: str = typer.Option(..., "--lead-lag", "-l"),
    display_transform: str = typer.Option("Level", "--transform", "-t"),
    country: str = typer.Option("US", "--country"),
    name: str | None = typer.Option(None, "--name"),
):
    """Register a single FRED series in dbo.MacroSeries and backfill its history."""
    loader = FredLoader()
    series_def = loader.build_series_def(
        series_code=series_code,
        external_id=external_id,
        country=country,
        category=category,
        lead_lag=lead_lag,
        display_transform=display_transform,
        name=name,
    )
    repository.upsert_macro_series(series_def)
    rows = loader.fetch_observations(series_code, external_id)
    repository.upsert_macro_observations(series_code, rows)
    print(f"Added {series_code} ({external_id}) and upserted {len(rows):,} observations.")


@macro_app.command("update")
def update_macro(
    full_update: bool = False,
    series: str | None = typer.Option(None, "--series", "-s"),
):
    """Fetch and upsert observations for active FRED series."""
    entries = repository.get_active_macro_series(source="FRED", series_code=series)
    if not entries:
        target = series or "active FRED series"
        print(f"No matching macro series found for {target}.")
        return

    loader = FredLoader()
    for entry in entries:
        if not entry.external_id:
            print(f"Skipping {entry.series_code}: missing ExternalId.")
            continue

        start_date = None

        print(
            f"Fetching {entry.series_code} ({entry.external_id}) "
            f"from {start_date or 'beginning'}..."
        )
        rows = loader.fetch_observations(
            series_code=entry.series_code,
            external_id=entry.external_id,
            start_date=start_date,
        )
        if not rows:
            print(f"No observations returned for {entry.series_code}.")
            continue

        repository.upsert_macro_observations(entry.series_code, rows)
        print(f"Upserted {len(rows):,} observations for {entry.series_code}.")


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context, full_update: bool = False):
    if ctx.invoked_subcommand is None:
        update_existing(full_update=full_update)


def update_existing(full_update: bool = False):
    latest_entries = repository.get_latest_entries()

    for e in latest_entries:
        print(f"Updating: {e.ticker} (latest: {e.latest_entry})")
        history = (
            get_daily_history(e.ticker)
            if full_update
            else get_missing_daily(e)
        )
        if history is None:
            continue

        repository.upsert_equity_data(history.ohlcv, history.dividends, history.splits)
        print(
            f"Upserted {len(history.ohlcv):,} OHLCV, "
            f"{len(history.dividends):,} dividends, "
            f"{len(history.splits):,} splits for {e.ticker}."
        )


if __name__ == "__main__":
    app()