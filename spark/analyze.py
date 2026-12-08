"""
PySpark job: NYC Yellow Taxi analysis.

Reads Parquet trip files, cleans them, runs several aggregations and writes ONE
small JSON file that the dashboard reads.

Run on Dataproc:
  gcloud dataproc jobs submit pyspark spark/analyze.py --cluster=taxi-cluster \
     --region=europe-west1 -- --input "gs://BUCKET/raw/yellow_tripdata_2024-*.parquet" \
     --zones gs://BUCKET/zones/taxi_zone_lookup.csv --output gs://BUCKET/results/latest

Run locally (testing):
  python spark/analyze.py --input sample_data/trips.parquet --zones sample_data/zones.csv --output out/results
"""
import argparse
import json
import time
from datetime import datetime, timezone

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

DAYS = {1: "Sun", 2: "Mon", 3: "Tue", 4: "Wed", 5: "Thu", 6: "Fri", 7: "Sat"}
PAYMENT = {1: "Credit card", 2: "Cash", 3: "No charge", 4: "Dispute", 5: "Unknown", 6: "Voided"}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="Parquet path or glob (local or gs://)")
    p.add_argument("--zones", help="taxi_zone_lookup.csv (optional, adds zone names)")
    p.add_argument("--output", required=True, help="Output folder for results JSON")
    return p.parse_args()


def rows(df, cols):
    """Collect a small DataFrame into a list of dicts with plain Python types."""
    return [{c: r[c] for c in cols} for r in df.collect()]


def main():
    args = parse_args()
    spark = SparkSession.builder.appName("taxi-analysis").getOrCreate()
    t0 = time.time()

    raw = spark.read.parquet(args.input)
    df = raw.select(
        F.col("tpep_pickup_datetime").alias("pickup"),
        F.col("PULocationID").cast("int").alias("pu"),
        F.col("DOLocationID").cast("int").alias("do"),
        F.col("trip_distance").cast("double").alias("distance"),
        F.col("fare_amount").cast("double").alias("fare"),
        F.col("tip_amount").cast("double").alias("tip"),
        F.col("total_amount").cast("double").alias("total"),
        F.col("payment_type").cast("int").alias("payment"),
    )

    # Cleaning: remove impossible rows
    clean = df.filter(
        (F.col("fare") > 0) & (F.col("fare") < 500)
        & (F.col("distance") > 0) & (F.col("distance") < 100)
        & F.col("pickup").isNotNull()
    ).cache()

    rows_raw = raw.count()
    rows_clean = clean.count()

    # 1. Overall numbers
    t = clean.agg(
        F.avg("fare").alias("avg_fare"),
        F.avg("distance").alias("avg_distance"),
        F.sum("total").alias("revenue"),
    ).collect()[0]

    # 2. Trips and average fare per hour of day
    by_hour = (
        clean.groupBy(F.hour("pickup").alias("hour"))
        .agg(F.count("*").alias("trips"), F.avg("fare").alias("avg_fare"))
        .orderBy("hour")
    )

    # 3. Trips per day of week
    by_dow = (
        clean.groupBy(F.dayofweek("pickup").alias("dow"))
        .agg(F.count("*").alias("trips"), F.avg("fare").alias("avg_fare"))
        .orderBy("dow")
    )

    # 4. Trips per month
    by_month = (
        clean.groupBy(F.date_format("pickup", "yyyy-MM").alias("month"))
        .agg(F.count("*").alias("trips"))
        .orderBy("month")
    )

    # 5. Payment type split
    by_payment = clean.groupBy("payment").agg(
        F.count("*").alias("trips"), F.avg("tip").alias("avg_tip")
    ).orderBy(F.desc("trips"))

    # 6/7. Top routes and busiest pickup zones, with zone names (broadcast join)
    if args.zones:
        zones = (
            spark.read.option("header", True).csv(args.zones)
            .select(F.col("LocationID").cast("int").alias("id"), F.col("Zone").alias("zone"))
        )
    else:
        zones = spark.range(0, 300).select(
            F.col("id").cast("int"), F.concat(F.lit("Zone "), F.col("id")).alias("zone")
        )
    pu_z = F.broadcast(zones.withColumnRenamed("id", "pu").withColumnRenamed("zone", "pu_zone"))
    do_z = F.broadcast(zones.withColumnRenamed("id", "do").withColumnRenamed("zone", "do_zone"))

    top_routes = (
        clean.groupBy("pu", "do").agg(F.count("*").alias("trips"), F.avg("fare").alias("avg_fare"))
        .orderBy(F.desc("trips")).limit(15)
        .join(pu_z, "pu", "left").join(do_z, "do", "left")
        .orderBy(F.desc("trips"))
    )

    top_pickups = (
        clean.groupBy("pu").agg(
            F.count("*").alias("trips"),
            F.avg("fare").alias("avg_fare"),
            F.avg("tip").alias("avg_tip"),
        )
        .orderBy(F.desc("trips")).limit(15)
        .join(pu_z, "pu", "left")
        .orderBy(F.desc("trips"))
    )

    result = {
        "meta": {
            "input": args.input,
            "rows_raw": rows_raw,
            "rows_clean": rows_clean,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "totals": {
            "avg_fare": round(t["avg_fare"], 2),
            "avg_distance": round(t["avg_distance"], 2),
            "revenue": round(t["revenue"], 2),
        },
        "by_hour": [
            {"hour": r["hour"], "trips": r["trips"], "avg_fare": round(r["avg_fare"], 2)}
            for r in by_hour.collect()
        ],
        "by_dow": [
            {"day": DAYS[r["dow"]], "trips": r["trips"], "avg_fare": round(r["avg_fare"], 2)}
            for r in by_dow.collect()
        ],
        "by_month": rows(by_month, ["month", "trips"]),
        "by_payment": [
            {"type": PAYMENT.get(r["payment"], "Other"), "trips": r["trips"],
             "avg_tip": round(r["avg_tip"], 2)}
            for r in by_payment.collect()
        ],
        "top_routes": [
            {"from": r["pu_zone"] or str(r["pu"]), "to": r["do_zone"] or str(r["do"]),
             "trips": r["trips"], "avg_fare": round(r["avg_fare"], 2)}
            for r in top_routes.collect()
        ],
        "top_pickups": [
            {"zone": r["pu_zone"] or str(r["pu"]), "trips": r["trips"],
             "avg_fare": round(r["avg_fare"], 2), "avg_tip": round(r["avg_tip"], 2)}
            for r in top_pickups.collect()
        ],
    }
    result["meta"]["job_seconds"] = round(time.time() - t0, 1)

    # Write a single text file (replace old output if it exists)
    path = spark._jvm.org.apache.hadoop.fs.Path(args.output)
    fs = path.getFileSystem(spark._jsc.hadoopConfiguration())
    if fs.exists(path):
        fs.delete(path, True)
    spark.sparkContext.parallelize([json.dumps(result)], 1).saveAsTextFile(args.output)

    print(f"DONE rows_raw={rows_raw} rows_clean={rows_clean} seconds={result['meta']['job_seconds']}")
    spark.stop()


if __name__ == "__main__":
    main()
