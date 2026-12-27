"""Configuration, paths, and business rule constants for Zippto Night Owl Analytics."""

from pathlib import Path
import json
import pandas as pd

# Project root: .../Zippto-Night-Owl-Analytics
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = ROOT_DIR / "data" / "raw"
DATA_PROCESSED_DIR = ROOT_DIR / "data" / "processed"
SQL_DIR = ROOT_DIR / "sql"
OUTPUTS_DIR = ROOT_DIR / "outputs"
REPORTS_DIR = ROOT_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"

DB_PATH = DATA_PROCESSED_DIR / "zippto_analytics.duckdb"

# Ensure output directories exist
for _d in (DATA_PROCESSED_DIR, SQL_DIR, OUTPUTS_DIR, REPORTS_DIR, FIGURES_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Timezone and experiment calendar constants
TZ_IST = "Asia/Kolkata"
DATASET_START_IST = pd.Timestamp("2026-08-03 00:00:00", tz=TZ_IST)   # Week 1 Monday
LAUNCH_TS_IST = pd.Timestamp("2026-09-28 00:00:00", tz=TZ_IST)       # Week 9 Monday (Night Owl launch)
DATASET_END_DATE = pd.Timestamp("2026-11-22").date()                 # Week 16 Sunday (112 days / 56 post-launch nights)

NIGHT_START_HOUR = 0   # inclusive
NIGHT_END_HOUR = 4     # exclusive -> 00:00:00 to 03:59:59 IST

# Canonical city mapping (keys are stripped and lowercased)
CITY_NORMALIZATION_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

CANONICAL_CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


def load_cost_sheet() -> dict:
    """Load exact accounting parameters from raw cost_sheet.json."""
    cost_path = DATA_RAW_DIR / "cost_sheet.json"
    with open(cost_path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_rider_cost_by_hour() -> pd.DataFrame:
    """Load exact hourly rider cost table from raw cost_rider_by_hour.csv."""
    return pd.read_csv(DATA_RAW_DIR / "cost_rider_by_hour.csv")
