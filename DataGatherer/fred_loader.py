from datetime import date
import os

from fredapi import Fred
import pandas as pd

from dotenv import load_dotenv

from repository import MacroSeriesDef


class FredLoader:
    def __init__(self, api_key: str | None = None):
        load_dotenv()
        resolved_key = api_key or os.environ.get("FRED_API_KEY")
        if not resolved_key:
            raise RuntimeError(
                "FRED_API_KEY is not set. Add it to .env or your environment variables."
            )
        self._client = Fred(api_key=resolved_key)

    def fetch_series_info(self, external_id: str) -> dict:
        info = self._client.get_series_info(external_id)
        return info.to_dict() if hasattr(info, "to_dict") else dict(info)

    def build_series_def(
        self,
        series_code: str,
        external_id: str,
        category: str,
        lead_lag: str,
        display_transform: str = "Level",
        country: str = "US",
        name: str | None = None,
    ) -> MacroSeriesDef:
        info = self.fetch_series_info(external_id)
        resolved_name = (name or str(info.get("title") or series_code)).strip()[:200]
        units = str(info.get("units") or info.get("units_short") or "Unknown").strip()[:64]
        frequency = info.get("frequency_short")
        seasonal_adj = info.get("seasonal_adjustment_short")

        return MacroSeriesDef(
            series_code=series_code,
            name=resolved_name,
            country=country.upper(),
            category=category,
            lead_lag=lead_lag,
            frequency=frequency,
            units=units,
            seasonal_adjustment=seasonal_adj,
            display_transform=display_transform,
            source="FRED",
            external_id=external_id,
        )


    def fetch_observations(
        self,
        series_code: str,
        external_id: str,
        start_date: date | None = None,
    ) -> list[tuple[str, date, float]]:
        kwargs = {}
        if start_date is not None:
            kwargs["observation_start"] = start_date.isoformat()

        series = self._client.get_series(external_id, **kwargs)
        if series is None or series.empty:
            return []

        clean = series.dropna()
        return [
            (series_code, pd.Timestamp(obs_date).date(), float(val))
            for obs_date, val in clean.items()
        ]
