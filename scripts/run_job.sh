#!/usr/bin/env bash
# Submit the Spark job to the main (autoscaling) cluster.
# Usage: PROJECT=my-project ./scripts/run_job.sh [input-glob]
set -euo pipefail
PROJECT="${PROJECT:?set PROJECT=your-project-id}"
REGION="${REGION:-europe-west1}"
BUCKET="${PROJECT}-taxi-data"
INPUT="${1:-gs://${BUCKET}/raw/yellow_tripdata_2024-*.parquet}"

gcloud dataproc jobs submit pyspark spark/analyze.py \
  --project "$PROJECT" --region "$REGION" --cluster taxi-cluster \
  -- --input "$INPUT" \
     --zones "gs://${BUCKET}/zones/taxi_zone_lookup.csv" \
     --output "gs://${BUCKET}/results/latest"
