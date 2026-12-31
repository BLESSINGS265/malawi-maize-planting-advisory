# Malawi Maize Planting Advisory

When should a smallholder near Lilongwe sow rainfed maize?

> **Status: method demonstration.** All figures and numbers below come from **simulated** weather. They are not observations and must not be used as planting advice. The code can fetch NASA POWER data; rerun it and replace these results before drawing conclusions about Lilongwe.

## Business problem
Rainfed maize depends on when the rains arrive. Sow too early and a dry spell can kill seedlings; sow too late and the rains can fail at flowering or grain filling. This project turns daily weather history into a probability for each sowing date.

## Key insights (simulated data, 30 seasons)
| Finding | Result |
|---|---|
| Broad favourable period | 1 to 21 December: all crop criteria met in 87–93% of seasons |
| Top-scoring window | 16 to 21 December (within 5 points of the best date) |
| Dry sowing on 1 November | 3% of seasons meet all criteria |
| "Sow with the first 25 mm in 10 days", from 1 November | 80% success, median date 2 December |
| Same rule, from 1 December | 87% success |

With 30 seasons, one season is about 3 percentage points, so small differences between December dates are not meaningful. The preferred window also shifts when thresholds change (see the sensitivity table in the notebook).

## Methodology
1. **Data:** daily rainfall, temperature and root-zone wetness, 1996/97 to 2025/26. Either a seeded simulator (default) or NASA POWER (`PRECTOTCORR`, `T2M`, `T2M_MAX`, `T2M_MIN`, `GWETROOT`) for -13.9626, 33.7741.
2. **Cleaning:** fill values (-999) and impossible values removed; short temperature and soil gaps interpolated; rainfall never filled.
3. **Scoring:** for each sowing date, the share of seasons meeting all of:

| Criterion | Working assumption |
|---|---|
| Establishment | no 10-day dry spell (under 1 mm a day) in the first 30 days |
| Season water | at least 450 mm over 120 days |
| Flowering water | at least 70 mm between days 55 and 75 |
| Heat | mean daily maximum at flowering of 32 °C or less |

The sowing trigger is at least 25 mm of rain in the previous 10 days. These thresholds are assumptions that have not been calibrated against yields. Soil wetness is described in the climate chart but is not part of the score.

## Results
![Seasonal climate](images/climate_overview.png)
![Sowing window scores](images/sowing_window_scores.png)
![Trigger dates](images/trigger_dates.png)

## Run it
Requires Python 3.12 or later.
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
jupyter notebook notebooks/maize_sowing_analysis.ipynb
```
For real data, set `DATA_SOURCE = "nasa_power"` in the first code cell and run all cells. This needs internet access. Then update the numbers in this README.

## Repository
```
├── README.md
├── requirements.txt
├── notebooks/maize_sowing_analysis.ipynb
├── src/advisory_model.py
└── images/
```

## Limitations and next steps
- Run on NASA POWER data and compare it with a local rain gauge.
- Calibrate thresholds with local agronomists and yield records.
- Cover maize maturity groups and more than one location.
- Add seasonal forecast information such as El Niño state.
