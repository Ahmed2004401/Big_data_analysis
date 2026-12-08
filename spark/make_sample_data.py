"""Make fake taxi data for testing the pipeline without internet (NOT for the demo)."""
import sys

import numpy as np
import pandas as pd

n = int(sys.argv[1]) if len(sys.argv) > 1 else 200_000
out = sys.argv[2] if len(sys.argv) > 2 else "sample_data"

import os
os.makedirs(out, exist_ok=True)

rng = np.random.default_rng(1)
start = pd.Timestamp("2024-01-01")
secs = rng.integers(0, 90 * 24 * 3600, n)
# more trips in the evening
pickup = start + pd.to_timedelta(secs, unit="s")
dist = rng.gamma(2.0, 1.6, n).round(2)
df = pd.DataFrame({
    "tpep_pickup_datetime": pickup,
    "tpep_dropoff_datetime": pickup + pd.to_timedelta(dist * 240, unit="s"),
    "PULocationID": rng.integers(1, 266, n),
    "DOLocationID": rng.integers(1, 266, n),
    "trip_distance": dist,
    "fare_amount": (3 + dist * 2.6 + rng.normal(0, 1, n)).round(2),
    "tip_amount": rng.gamma(1.5, 1.2, n).round(2),
    "total_amount": (5 + dist * 3.2).round(2),
    "payment_type": rng.choice([1, 2, 3, 4], n, p=[0.7, 0.25, 0.03, 0.02]),
})
df.to_parquet(f"{out}/trips.parquet", coerce_timestamps="us", allow_truncated_timestamps=True)
pd.DataFrame({
    "LocationID": range(1, 266),
    "Borough": "Test",
    "Zone": [f"Test Zone {i}" for i in range(1, 266)],
}).to_csv(f"{out}/zones.csv", index=False)
print("written", n, "rows to", out)
