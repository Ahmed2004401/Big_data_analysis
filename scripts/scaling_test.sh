#!/usr/bin/env bash
# Scalability proof for Spark: run the SAME job on clusters with 2, 4 and 6 workers,
# record how long each takes, then delete the temporary cluster.
# Usage: PROJECT=my-project ./scripts/scaling_test.sh
# Output: scaling_results.csv  (then run: python scripts/plot_results.py)
#
# Needs enough vCPU quota (workers x 2 vCPU + 2 for the master). If 6 workers fails on quota,
# use:  WORKER_COUNTS="2 4" ./scripts/scaling_test.sh
set -euo pipefail
PROJECT="${PROJECT:?set PROJECT=your-project-id}"
REGION="${REGION:-europe-west1}"
ZONE="${ZONE:-europe-west1-b}"
BUCKET="${PROJECT}-taxi-data"
INPUT="gs://${BUCKET}/raw/yellow_tripdata_2024-*.parquet"
WORKER_COUNTS="${WORKER_COUNTS:-2 4 6}"
SA="dataproc-spark@${PROJECT}.iam.gserviceaccount.com"

echo "workers,seconds" > scaling_results.csv

for N in $WORKER_COUNTS; do
  NAME="scale-test-${N}"
  echo "=== Creating cluster with $N workers ==="
  gcloud dataproc clusters create "$NAME" --project "$PROJECT" --region "$REGION" --zone "$ZONE" \
    --master-machine-type e2-standard-2 --worker-machine-type e2-standard-2 \
    --master-boot-disk-size 50 --worker-boot-disk-size 50 \
    --num-workers "$N" --image-version 2.2-debian12 \
    --service-account "$SA" --scopes cloud-platform

  START=$(date +%s)
  gcloud dataproc jobs submit pyspark spark/analyze.py \
    --project "$PROJECT" --region "$REGION" --cluster "$NAME" \
    -- --input "$INPUT" \
       --zones "gs://${BUCKET}/zones/taxi_zone_lookup.csv" \
       --output "gs://${BUCKET}/results/scale-test-${N}"
  END=$(date +%s)

  echo "$N,$((END - START))" >> scaling_results.csv
  echo "=== $N workers: $((END - START)) s ==="

  gcloud dataproc clusters delete "$NAME" --project "$PROJECT" --region "$REGION" --quiet
done

cat scaling_results.csv
