from contextlib import closing
from datetime import date

import pyodbc
from pydantic import BaseModel

from database_connection import get_connection


class Symbol(BaseModel):
    ticker: str
    name: str
    asset_class: str = "Equity"


def get_all_symbols():
    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute("SELECT [Ticker], [Name], [AssetClass] FROM [dbo].[Instruments];")
            return [Symbol(ticker=s[0], name=s[1], asset_class=s[2]) for s in cursor.fetchall()]


class LatestEntry(BaseModel):
    ticker: str
    latest_entry: date | None = None


def get_latest_entries():
    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute("""SELECT
    i.[Ticker],
    MAX(o.[Date]) AS LatestDate
FROM dbo.Instruments AS i
LEFT JOIN dbo.OHLCVDaily AS o
    ON i.[Ticker] = o.[Ticker]
GROUP BY i.[Ticker];""")
            return [LatestEntry(ticker=s[0], latest_entry=s[1]) for s in cursor.fetchall()]


def upsert_equity_data(
    ohlcv_rows: list[tuple],
    div_rows: list[tuple] | None = None,
    split_rows: list[tuple] | None = None,
):
    if not ohlcv_rows and not div_rows and not split_rows:
        return

    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            try:
                cursor.fast_executemany = True

                if ohlcv_rows:
                    cursor.execute("""
                        CREATE TABLE #StageOHLCV (
                            Ticker VARCHAR(32), [Date] DATE,
                            [Open] DECIMAL(19,6), [High] DECIMAL(19,6),
                            [Low] DECIMAL(19,6), [Close] DECIMAL(19,6), Volume BIGINT
                        )
                    """)
                    cursor.setinputsizes([
                        (pyodbc.SQL_VARCHAR, 32, 0),
                        (pyodbc.SQL_TYPE_DATE, 0, 0),
                        (pyodbc.SQL_DOUBLE, 0, 0),
                        (pyodbc.SQL_DOUBLE, 0, 0),
                        (pyodbc.SQL_DOUBLE, 0, 0),
                        (pyodbc.SQL_DOUBLE, 0, 0),
                        (pyodbc.SQL_BIGINT, 0, 0),
                    ])
                    cursor.executemany(
                        "INSERT INTO #StageOHLCV VALUES (?,?,?,?,?,?,?)", ohlcv_rows
                    )
                    cursor.setinputsizes([])
                    cursor.execute("""
                        MERGE dbo.OHLCVDaily AS tgt
                        USING #StageOHLCV AS src
                           ON tgt.Ticker = src.Ticker AND tgt.[Date] = src.[Date]
                        WHEN MATCHED THEN
                            UPDATE SET [Open]=src.[Open], [High]=src.[High],
                                       [Low]=src.[Low], [Close]=src.[Close], Volume=src.Volume
                        WHEN NOT MATCHED THEN
                            INSERT (Ticker, [Date], [Open], [High], [Low], [Close], Volume)
                            VALUES (src.Ticker, src.[Date], src.[Open], src.[High], src.[Low], src.[Close], src.Volume);
                    """)

                if div_rows:
                    cursor.execute("""
                        CREATE TABLE #StageDiv (
                            Ticker VARCHAR(32), ExDate DATE, Amount DECIMAL(19,6)
                        )
                    """)
                    cursor.setinputsizes([
                        (pyodbc.SQL_VARCHAR, 32, 0),
                        (pyodbc.SQL_TYPE_DATE, 0, 0),
                        (pyodbc.SQL_DOUBLE, 0, 0),
                    ])
                    cursor.executemany("INSERT INTO #StageDiv VALUES (?,?,?)", div_rows)
                    cursor.setinputsizes([])
                    cursor.execute("""
                        MERGE dbo.DividendEvents AS tgt
                        USING #StageDiv AS src
                           ON tgt.Ticker = src.Ticker
                          AND tgt.ExDividendDate = src.ExDate
                          AND tgt.DividendType = 'Regular'
                        WHEN MATCHED THEN UPDATE SET Amount = src.Amount
                        WHEN NOT MATCHED THEN
                            INSERT (Ticker, ExDividendDate, Amount)
                            VALUES (src.Ticker, src.ExDate, src.Amount);
                    """)

                if split_rows:
                    cursor.execute("""
                        CREATE TABLE #StageSplit (
                            Ticker VARCHAR(32), SplitDate DATE, SplitRatio DECIMAL(19,6)
                        )
                    """)
                    cursor.setinputsizes([
                        (pyodbc.SQL_VARCHAR, 32, 0),
                        (pyodbc.SQL_TYPE_DATE, 0, 0),
                        (pyodbc.SQL_DOUBLE, 0, 0),
                    ])
                    cursor.executemany("INSERT INTO #StageSplit VALUES (?,?,?)", split_rows)
                    cursor.setinputsizes([])
                    cursor.execute("""
                        MERGE dbo.StockSplits AS tgt
                        USING #StageSplit AS src
                           ON tgt.Ticker = src.Ticker AND tgt.SplitDate = src.SplitDate
                        WHEN MATCHED THEN UPDATE SET SplitRatio = src.SplitRatio
                        WHEN NOT MATCHED THEN
                            INSERT (Ticker, SplitDate, SplitRatio)
                            VALUES (src.Ticker, src.SplitDate, src.SplitRatio);
                    """)

                connection.commit()
            except Exception:
                connection.rollback()
                raise


def upsert_option_chain(snapshot_date: date, rows: list[tuple]):
    if not rows:
        return

    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            try:
                cursor.fast_executemany = True

                cursor.execute("""
                    CREATE TABLE #StageOpt (
                        OptionSymbol VARCHAR(32), RootSymbol VARCHAR(16),
                        UnderlyingTicker VARCHAR(32), ExpirationDate DATE,
                        OptionType CHAR(1), ExerciseStyle CHAR(1),
                        StrikePrice DECIMAL(19,6),
                        [Close] DECIMAL(19,6), Bid DECIMAL(19,6), Ask DECIMAL(19,6),
                        Volume BIGINT, OpenInterest BIGINT, LastTradeDateUtc DATETIME2(0)
                    )
                """)
                cursor.setinputsizes([
                    (pyodbc.SQL_VARCHAR, 32, 0),
                    (pyodbc.SQL_VARCHAR, 16, 0),
                    (pyodbc.SQL_VARCHAR, 32, 0),
                    (pyodbc.SQL_VARCHAR, 10, 0),
                    (pyodbc.SQL_CHAR, 1, 0),
                    (pyodbc.SQL_CHAR, 1, 0),
                    (pyodbc.SQL_DOUBLE, 0, 0),
                    (pyodbc.SQL_DOUBLE, 0, 0),
                    (pyodbc.SQL_DOUBLE, 0, 0),
                    (pyodbc.SQL_DOUBLE, 0, 0),
                    (pyodbc.SQL_BIGINT, 0, 0),
                    (pyodbc.SQL_BIGINT, 0, 0),
                    (pyodbc.SQL_TYPE_TIMESTAMP, 0, 0),
                ])
                cursor.executemany(
                    "INSERT INTO #StageOpt VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows
                )
                cursor.setinputsizes([])

                cursor.execute("""
                    MERGE dbo.OptionContracts AS tgt
                    USING (
                        SELECT DISTINCT OptionSymbol, RootSymbol, UnderlyingTicker,
                                        ExpirationDate, OptionType, ExerciseStyle, StrikePrice
                        FROM #StageOpt
                    ) AS src
                       ON tgt.OptionSymbol = src.OptionSymbol
                    WHEN NOT MATCHED THEN
                        INSERT (OptionSymbol, RootSymbol, UnderlyingTicker,
                                ExpirationDate, OptionType, ExerciseStyle, StrikePrice)
                        VALUES (src.OptionSymbol, src.RootSymbol, src.UnderlyingTicker,
                                src.ExpirationDate, src.OptionType, src.ExerciseStyle, src.StrikePrice);
                """)

                cursor.execute("""
                    MERGE dbo.OptionPricesDaily AS tgt
                    USING (
                        SELECT c.OptionId, ? AS [Date], s.[Close], s.Bid, s.Ask,
                               s.Volume, s.OpenInterest, s.LastTradeDateUtc
                        FROM #StageOpt s
                        JOIN dbo.OptionContracts c ON c.OptionSymbol = s.OptionSymbol
                    ) AS src
                       ON tgt.OptionId = src.OptionId AND tgt.[Date] = src.[Date]
                    WHEN MATCHED THEN
                        UPDATE SET [Close]=src.[Close], Bid=src.Bid, Ask=src.Ask,
                                   Volume=src.Volume, OpenInterest=src.OpenInterest,
                                   LastTradeDateUtc=src.LastTradeDateUtc
                    WHEN NOT MATCHED THEN
                        INSERT (OptionId, [Date], [Close], Bid, Ask, Volume, OpenInterest, LastTradeDateUtc)
                        VALUES (src.OptionId, src.[Date], src.[Close], src.Bid, src.Ask,
                                src.Volume, src.OpenInterest, src.LastTradeDateUtc);
                """, snapshot_date)

                connection.commit()
            except Exception:
                connection.rollback()
                raise


def upsert_yield_curve(rows: list[tuple]):
    if not rows:
        return

    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            try:
                cursor.fast_executemany = True

                cursor.execute("""
                    CREATE TABLE #StageYield (
                        CurveCode VARCHAR(16), [Date] DATE, TenorMonths INT, Yield DECIMAL(10,6)
                    )
                """)
                cursor.setinputsizes([
                    (pyodbc.SQL_VARCHAR, 16, 0),
                    (pyodbc.SQL_TYPE_DATE, 0, 0),
                    (pyodbc.SQL_INTEGER, 0, 0),
                    (pyodbc.SQL_DOUBLE, 0, 0),
                ])
                cursor.executemany("INSERT INTO #StageYield VALUES (?,?,?,?)", rows)
                cursor.setinputsizes([])
                cursor.execute("""
                    MERGE dbo.YieldCurveDaily AS tgt
                    USING #StageYield AS src
                       ON tgt.CurveCode = src.CurveCode
                      AND tgt.[Date] = src.[Date]
                      AND tgt.TenorMonths = src.TenorMonths
                    WHEN MATCHED THEN UPDATE SET Yield = src.Yield
                    WHEN NOT MATCHED THEN
                        INSERT (CurveCode, [Date], TenorMonths, Yield)
                        VALUES (src.CurveCode, src.[Date], src.TenorMonths, src.Yield);
                """)

                connection.commit()
            except Exception:
                connection.rollback()
                raise


def insert_new_symbol(symbol: Symbol):
    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute("""
                if not exists (
                    select 1
                    from dbo.Instruments
                    where Ticker = ?
                )
                    insert into dbo.Instruments (Ticker, Name, AssetClass)
                    values (?, ?, ?)
                else
                    update dbo.Instruments
                    set Name = ?, AssetClass = ?
                    where Ticker = ?
            """, symbol.ticker, symbol.ticker, symbol.name, symbol.asset_class, symbol.name, symbol.asset_class, symbol.ticker)

            connection.commit()


class MacroSeriesDef(BaseModel):
    series_code: str
    name: str
    country: str = "US"
    category: str
    lead_lag: str
    frequency: str
    units: str
    seasonal_adjustment: str | None = None
    display_transform: str = "Level"
    source: str = "FRED"
    external_id: str | None = None
    is_active: bool = True


class LatestMacroEntry(BaseModel):
    series_code: str
    external_id: str | None = None
    frequency: str
    latest_date: date | None = None


def upsert_macro_series(series: MacroSeriesDef):
    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            try:
                cursor.execute(
                    """
                    MERGE dbo.MacroSeries AS tgt
                    USING (
                        SELECT
                            ? AS SeriesCode,
                            ? AS Name,
                            ? AS Country,
                            ? AS Category,
                            ? AS LeadLag,
                            ? AS Frequency,
                            ? AS Units,
                            ? AS SeasonalAdjustment,
                            ? AS DisplayTransform,
                            ? AS Source,
                            ? AS ExternalId,
                            ? AS IsActive
                    ) AS src
                       ON tgt.SeriesCode = src.SeriesCode
                    WHEN MATCHED THEN
                        UPDATE SET
                            Name = src.Name,
                            Country = src.Country,
                            Category = src.Category,
                            LeadLag = src.LeadLag,
                            Frequency = src.Frequency,
                            Units = src.Units,
                            SeasonalAdjustment = src.SeasonalAdjustment,
                            DisplayTransform = src.DisplayTransform,
                            Source = src.Source,
                            ExternalId = src.ExternalId,
                            IsActive = src.IsActive
                    WHEN NOT MATCHED THEN
                        INSERT (
                            SeriesCode, Name, Country, Category, LeadLag,
                            Frequency, Units, SeasonalAdjustment, DisplayTransform,
                            Source, ExternalId, IsActive
                        )
                        VALUES (
                            src.SeriesCode, src.Name, src.Country, src.Category, src.LeadLag,
                            src.Frequency, src.Units, src.SeasonalAdjustment, src.DisplayTransform,
                            src.Source, src.ExternalId, src.IsActive
                        );
                    """,
                    series.series_code,
                    series.name,
                    series.country,
                    series.category,
                    series.lead_lag,
                    series.frequency,
                    series.units,
                    series.seasonal_adjustment,
                    series.display_transform,
                    series.source,
                    series.external_id,
                    series.is_active,
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise


def get_active_macro_series(
    source: str = "FRED",
    series_code: str | None = None,
) -> list[LatestMacroEntry]:
    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            sql = """
                SELECT
                    s.SeriesCode,
                    s.ExternalId,
                    s.Frequency,
                    MAX(o.ObservationDate) AS LatestDate
                FROM dbo.MacroSeries AS s
                LEFT JOIN dbo.MacroObservations AS o
                    ON s.SeriesCode = o.SeriesCode
                WHERE s.IsActive = 1
                  AND s.Source = ?
            """
            params: list = [source]
            if series_code is not None:
                sql += " AND s.SeriesCode = ?"
                params.append(series_code)
            sql += " GROUP BY s.SeriesCode, s.ExternalId, s.Frequency ORDER BY s.SeriesCode;"

            cursor.execute(sql, *params)
            return [
                LatestMacroEntry(
                    series_code=r[0],
                    external_id=r[1],
                    frequency=r[2],
                    latest_date=r[3],
                )
                for r in cursor.fetchall()
            ]


def upsert_macro_observations(series_code: str, rows: list[tuple]):
    if not rows:
        return

    with closing(get_connection()) as connection:
        with closing(connection.cursor()) as cursor:
            try:
                cursor.fast_executemany = True

                cursor.execute("""
                    CREATE TABLE #StageMacro (
                        SeriesCode VARCHAR(64),
                        ObservationDate DATE,
                        [Value] DECIMAL(19, 6)
                    )
                """)
                cursor.setinputsizes([
                    (pyodbc.SQL_VARCHAR, 64, 0),
                    (pyodbc.SQL_TYPE_DATE, 0, 0),
                    (pyodbc.SQL_DOUBLE, 0, 0),
                ])
                cursor.executemany(
                    "INSERT INTO #StageMacro VALUES (?, ?, ?)", rows
                )
                cursor.setinputsizes([])

                cursor.execute("""
                    MERGE dbo.MacroObservations AS tgt
                    USING #StageMacro AS src
                       ON tgt.SeriesCode = src.SeriesCode
                      AND tgt.ObservationDate = src.ObservationDate
                    WHEN MATCHED THEN
                        UPDATE SET
                            [Value] = src.[Value],
                            UpdatedUtc = SYSUTCDATETIME()
                    WHEN NOT MATCHED THEN
                        INSERT (SeriesCode, ObservationDate, [Value])
                        VALUES (src.SeriesCode, src.ObservationDate, src.[Value]);
                """)

                cursor.execute(
                    """
                    UPDATE dbo.MacroSeries
                    SET LastUpdatedUtc = SYSUTCDATETIME()
                    WHERE SeriesCode = ?;
                    """,
                    series_code,
                )

                connection.commit()
            except Exception:
                connection.rollback()
                raise
