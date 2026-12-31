"""Data processing and sowing-window scoring for rainfed maize near Lilongwe, Malawi.

All thresholds are transparent working assumptions held in :data:`THRESHOLDS`.
They have not been calibrated against trial or yield data.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import requests

LILONGWE = {"latitude": -13.9626, "longitude": 33.7741}
POWER_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
# NASA POWER parameter -> local column name
POWER_PARAMETERS = {
    "PRECTOTCORR": "rain_mm",
    "T2M": "tmean_c",
    "T2M_MAX": "tmax_c",
    "T2M_MIN": "tmin_c",
    "GWETROOT": "soil_wetness",  # root-zone wetness, 0 (dry) to 1 (saturated)
}

THRESHOLDS = {
    "trigger_rain_mm": 25.0,     # rain in the 10 days up to sowing
    "dry_day_mm": 1.0,           # a day below this counts as dry
    "max_dry_spell_days": 9,     # longest tolerated run in the first 30 days
    "season_days": 120,          # medium-maturity maize
    "season_rain_mm": 450.0,
    "flower_start": 55,          # days after sowing
    "flower_end": 75,
    "flower_rain_mm": 70.0,
    "flower_tmax_c": 32.0,
}


def fetch_nasa_power(start: str, end: str, latitude: float = LILONGWE["latitude"],
                     longitude: float = LILONGWE["longitude"], timeout: int = 60) -> pd.DataFrame:
    """Download daily data from NASA POWER. Dates are ``YYYYMMDD`` strings.

    Raises ``requests.HTTPError`` on a failed request.
    """
    params = {"parameters": ",".join(POWER_PARAMETERS), "community": "AG",
              "latitude": latitude, "longitude": longitude,
              "start": start, "end": end, "format": "JSON"}
    response = requests.get(POWER_URL, params=params, timeout=timeout)
    response.raise_for_status()
    frame = pd.DataFrame(response.json()["properties"]["parameter"])
    frame.index = pd.to_datetime(frame.index, format="%Y%m%d")
    return frame.rename(columns=POWER_PARAMETERS).sort_index()


def simulate_weather(first_year: int = 1996, last_year: int = 2025, seed: int = 42) -> pd.DataFrame:
    """Generate synthetic daily weather shaped like a unimodal Lilongwe rainy season.

    Covers 1 July ``first_year`` to 30 June ``last_year + 1``. These are NOT
    observations: use them to demonstrate and test the pipeline only.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(f"{first_year}-07-01", f"{last_year + 1}-06-30")
    month = dates.month.to_numpy()
    # month: (wet-day probability, mean mm per wet day, mean temperature C)
    climate = {1: (.65, 11.0, 21.8), 2: (.62, 11.0, 21.7), 3: (.48, 9.0, 21.5),
               4: (.22, 6.5, 20.5), 5: (.05, 4.0, 18.5), 6: (.02, 2.0, 16.4),
               7: (.02, 2.0, 16.0), 8: (.01, 2.0, 18.0), 9: (.02, 3.0, 21.2),
               10: (.07, 5.0, 23.8), 11: (.24, 7.5, 24.1), 12: (.56, 10.0, 22.7)}
    p_wet, depth, temp = (np.array([climate[m][i] for m in month]) for i in range(3))

    season = np.where(month >= 7, dates.year, dates.year - 1)
    # Each season gets its own onset and overall wetness.
    for year in np.unique(season):
        mask = season == year
        onset = pd.Timestamp(year, 11, 25) + pd.Timedelta(days=int(rng.normal(0, 11)))
        early = mask & (dates >= pd.Timestamp(year, 10, 1)) & (dates < onset)
        p_wet[early] *= 0.35
        depth[mask] *= rng.lognormal(0, 0.15)

    rain = np.zeros(len(dates))
    wet = False
    for i in range(len(dates)):
        # Two-state Markov chain: wet and dry days cluster.
        probability = p_wet[i] + 0.25 * ((1 - p_wet[i]) if wet else -p_wet[i])
        wet = rng.random() < probability
        if wet:
            rain[i] = rng.gamma(0.8, depth[i] / 0.8)

    tmean = temp + rng.normal(0, 1.1, len(dates)) - 0.8 * (rain > 1)
    half_range = np.where(rain > 1, 4.5, 6.0)
    wetness = np.empty(len(dates))
    store = 30.0  # mm in a 150 mm root-zone bucket
    for i in range(len(dates)):
        store = np.clip(store + 0.85 * rain[i] - 4.0 * store / 150 - 0.3, 0, 150)
        wetness[i] = 0.2 + 0.7 * store / 150

    return pd.DataFrame({"rain_mm": rain, "tmean_c": tmean, "tmax_c": tmean + half_range,
                         "tmin_c": tmean - half_range, "soil_wetness": wetness},
                        index=dates).round(2)


def clean_data(frame: pd.DataFrame, max_gap: int = 3) -> pd.DataFrame:
    """Return a gap-free daily calendar with invalid values removed.

    ``-999`` (POWER's fill value) and impossible values become missing. Gaps of
    up to ``max_gap`` days are interpolated for temperature and soil wetness.
    Rainfall is never filled: a season with missing rain is skipped in scoring.
    """
    out = frame.sort_index()
    out = out[~out.index.duplicated()].replace(-999, np.nan)
    out = out.reindex(pd.date_range(out.index.min(), out.index.max()))
    out.loc[out["rain_mm"] < 0, "rain_mm"] = np.nan
    out.loc[~out["soil_wetness"].between(0, 1), "soil_wetness"] = np.nan
    for column in out.columns.drop("rain_mm"):
        missing = out[column].isna()
        gap = missing.groupby((~missing).cumsum()).transform("sum")
        filled = out[column].interpolate(limit_area="inside")
        out[column] = out[column].where(~(missing & (gap <= max_gap)), filled)
    return out


def longest_dry_spell(rain: pd.Series, dry_day_mm: float = THRESHOLDS["dry_day_mm"]) -> int:
    """Length of the longest run of days with rain below ``dry_day_mm``."""
    longest = current = 0
    for value in rain.to_numpy():
        current = current + 1 if value < dry_day_mm else 0
        longest = max(longest, current)
    return longest


def evaluate_sowing(data: pd.DataFrame, sow_date: pd.Timestamp, thresholds: dict = THRESHOLDS) -> dict | None:
    """Test one sowing date. Returns ``None`` if the data do not cover the whole crop."""
    t = thresholds
    day = pd.Timedelta(days=1)
    before = data.loc[sow_date - 9 * day: sow_date]
    crop = data.loc[sow_date + day: sow_date + t["season_days"] * day]
    if len(before) < 10 or len(crop) < t["season_days"]:
        return None
    flowering = crop.iloc[t["flower_start"] - 1: t["flower_end"]]
    if before["rain_mm"].isna().any() or crop["rain_mm"].isna().any() or flowering["tmax_c"].isna().any():
        return None
    result = {
        "trigger_met": before["rain_mm"].sum() >= t["trigger_rain_mm"],
        "establishment": longest_dry_spell(crop["rain_mm"].iloc[:30], t["dry_day_mm"]) <= t["max_dry_spell_days"],
        "season_water": crop["rain_mm"].sum() >= t["season_rain_mm"],
        "flowering_water": flowering["rain_mm"].sum() >= t["flower_rain_mm"],
        "heat": flowering["tmax_c"].mean() <= t["flower_tmax_c"],
    }
    result["success"] = all(result[k] for k in ("establishment", "season_water", "flowering_water", "heat"))
    return result


def _season_years(data: pd.DataFrame) -> range:
    return range(data.index.min().year, data.index.max().year + 1)


def score_sowing_windows(data: pd.DataFrame, start: str = "11-01", end: str = "01-10",
                         step_days: int = 5, thresholds: dict = THRESHOLDS) -> pd.DataFrame:
    """Share of seasons meeting each criterion for fixed calendar sowing dates.

    ``start`` and ``end`` are ``MM-DD``; the range may cross New Year.
    """
    first = pd.Timestamp(f"2001-{start}")
    last = pd.Timestamp(f"{2002 if end < start else 2001}-{end}")
    rows = []
    for nominal in pd.date_range(first, last, freq=f"{step_days}D"):
        results = []
        for year in _season_years(data):
            date = pd.Timestamp(year + nominal.year - 2001, nominal.month, nominal.day)
            outcome = evaluate_sowing(data, date, thresholds)
            if outcome:
                results.append(outcome)
        if results:
            rates = pd.DataFrame(results).mean()
            rows.append({"sowing_date": nominal.strftime("%d %b"), "seasons": len(results), **rates})
    return pd.DataFrame(rows)


def trigger_sowing_dates(data: pd.DataFrame, earliest: str = "11-01", latest: str = "01-10",
                         thresholds: dict = THRESHOLDS) -> pd.DataFrame:
    """Apply the rule "sow on the first day the rain trigger is met" to every season."""
    rows = []
    for year in _season_years(data):
        first = pd.Timestamp(f"{year}-{earliest}")
        last = pd.Timestamp(f"{year + (latest < earliest)}-{latest}")
        for date in pd.date_range(first, last):
            outcome = evaluate_sowing(data, date, thresholds)
            if outcome and outcome["trigger_met"]:
                rows.append({"season": f"{year}/{(year + 1) % 100:02d}", "sowing_date": date,
                             "days_after_1_nov": (date - pd.Timestamp(year, 11, 1)).days, **outcome})
                break
    return pd.DataFrame(rows)


def recommend_window(scores: pd.DataFrame, tolerance: float = 0.05) -> tuple[str, str]:
    """First and last date of the unbroken run around the best date within ``tolerance`` of it."""
    good = (scores["success"] >= scores["success"].max() - tolerance).to_numpy()
    low = high = int(scores["success"].to_numpy().argmax())
    while low > 0 and good[low - 1]:
        low -= 1
    while high < len(good) - 1 and good[high + 1]:
        high += 1
    return scores["sowing_date"].iloc[low], scores["sowing_date"].iloc[high]
