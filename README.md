# SET 472 - Big Data Analysis on Google Cloud (Spark on Dataproc)

Spark job on a managed Dataproc cluster analyses NYC Yellow Taxi trips (2024). Results go to Cloud Storage
and are shown on a login-protected dashboard on Cloud Run.

## Architecture

```
 Cloud Shell / laptop
        | gsutil cp (raw parquet + zone lookup)
        v
 +-----------------+   Spark job (PySpark)   +------------------------+
 | Cloud Storage   | <---------------------> | Dataproc cluster       |
 | raw/  results/  |   reads raw, writes     | 1 master + autoscaling |
 +-----------------+   results JSON          | workers (2 -> 4)       |
        ^                                    +------------------------+
        | read-only (dashboard service account)
 +-----------------+  HTTPS + login   +------+
 | Cloud Run       | <--------------- | User |
 | Flask dashboard |                  +------+
 +-----------------+
   ^ secrets: Secret Manager      Monitoring: dashboard + alert (Cloud Monitoring)
   ^ CI/CD: GitHub Actions        IaC: Terraform
```

| Requirement from brief | How this project meets it |
|---|---|
| Live public URL | Cloud Run service URL |
| 3+ services | Cloud Storage, Dataproc, Cloud Run, Secret Manager, Cloud Monitoring, Cloud Build |
| Authentication | Firebase Authentication (Google sign-in). The server verifies the Firebase ID token, then checks the email against an allowlist, then starts a session cookie (HttpOnly, Secure, SameSite) |
| Encryption | HTTPS on Cloud Run (in transit); Cloud Storage / disks encrypted by default (at rest) |
| Least privilege IAM | Separate service accounts: `dataproc-spark` (worker role + its bucket only), `dashboard-run` (read-only on bucket + its session-key secret). Public access to the bucket is blocked |
| Scalability | Dataproc autoscaling policy (2 -> 4 workers); Cloud Run autoscaling (max 5 instances); load tests below |
| Monitoring | Cloud Monitoring dashboard + alert policy (Terraform) |
| Automation | Terraform (infra) + GitHub Actions (test + deploy on every push to main) |
| Secrets | Secret Manager (session key), never in Git. The Firebase web config values are public by design |

Service models for the report: Cloud Storage = IaaS/PaaS storage service, Dataproc = PaaS (managed Spark),
Cloud Run = PaaS/FaaS-style serverless containers, Secret Manager and Monitoring = SaaS-like managed services.
Deployment model: public cloud.

## Folder map

```
spark/analyze.py          the Spark job
spark/make_sample_data.py fake data for local testing only
dashboard/                Flask app, Dockerfile, tests
terraform/                bucket, IAM, secrets, Dataproc + autoscaling, monitoring + alert
scripts/                  run_job.sh, scaling_test.sh, load_test.py, plot_results.py
.github/workflows/        CI/CD pipeline
```

## Deploy step by step (use Google Cloud Shell, it has gcloud, terraform and git)

### 0. Before anything
1. Create a Google Cloud project and link the student credit / free trial.
2. **Set a billing budget alert on day one** (Billing -> Budgets & alerts, e.g. 50 USD with email alerts).
3. In Cloud Shell:
   ```
   gcloud config set project YOUR_PROJECT_ID
   git clone YOUR_REPO_URL && cd YOUR_REPO
   ```

### 1. Infrastructure with Terraform
```
cd terraform
cp terraform.tfvars.example terraform.tfvars     # edit project_id and alert_email
terraform init
terraform apply
cd ..
```
This takes about 5-8 minutes. It creates the bucket, service accounts, secrets, Dataproc cluster with autoscaling,
the monitoring dashboard and the alert. Dataproc costs money while it runs, so delete or stop work when done
(`terraform apply -var create_cluster=false` removes the cluster only).

If apply fails on CPU quota, lower `max_workers` (e.g. `-var max_workers=3`) or pick another region.

### 2. Put the data in the bucket
```
export PROJECT=YOUR_PROJECT_ID
export BUCKET=${PROJECT}-taxi-data
mkdir data && cd data
for m in 01 02 03 04 05 06 07 08 09 10 11 12; do
  curl -O https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-$m.parquet
done
curl -O https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv
gsutil -m cp yellow_tripdata_2024-*.parquet gs://$BUCKET/raw/
gsutil cp taxi_zone_lookup.csv gs://$BUCKET/zones/
cd ..
```
12 months is roughly 40 million rows. If time is short, only download 3 months (the job reads whatever matches the glob).
If these URLs have changed, find the files on the NYC TLC "Trip Record Data" page.

### 3. Run the Spark job
```
PROJECT=$PROJECT ./scripts/run_job.sh
```
Open the Dataproc console while it runs and screenshot the cluster and job (worker count going up = autoscaling evidence).
The result is written to `gs://BUCKET/results/latest/part-00000`.

### 4. Firebase Authentication and dashboard deploy
1. Open console.firebase.google.com, **Add project**, choose your existing Google Cloud project (stay on the free Spark plan).
2. Build -> Authentication -> Get started -> Sign-in method -> enable **Google**.
3. Project settings -> Your apps -> add a **Web app** and copy `apiKey` and `appId` (public values, not secrets).
4. After the first deploy, Authentication -> Settings -> Authorized domains -> add your `*.run.app` domain.
```
# session key (value is NOT stored in Git)
openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add flask-secret-key --data-file=-

gcloud run deploy taxi-dashboard --source dashboard --region europe-west1 \
  --service-account dashboard-run@${PROJECT}.iam.gserviceaccount.com \
  --allow-unauthenticated --max-instances 5 --concurrency 20 \
  --set-env-vars "^@^RESULTS_URI=gs://${BUCKET}/results/latest@FIREBASE_PROJECT_ID=${PROJECT}@FIREBASE_API_KEY=YOUR_API_KEY@FIREBASE_AUTH_DOMAIN=${PROJECT}.firebaseapp.com@FIREBASE_APP_ID=YOUR_APP_ID@ALLOWED_EMAILS=a@gmail.com,b@gmail.com" \
  --set-secrets SECRET_KEY=flask-secret-key:latest
```
`--allow-unauthenticated` only means anyone can reach the login page. The data needs a Google account that is on `ALLOWED_EMAILS`.
To add a teammate later, redeploy with their email added to `ALLOWED_EMAILS`.

### 5. CI/CD (GitHub Actions)
1. Create a service account for CI with roles: Cloud Run Admin, Cloud Build Editor, Storage Admin,
   Artifact Registry Writer, Service Account User, Secret Manager Accessor.
2. Create a key for it and paste the JSON into the GitHub secret `GCP_SA_KEY`. Add the secret `GCP_PROJECT`.
   Also add `FIREBASE_API_KEY`, `FIREBASE_APP_ID` and `ALLOWED_EMAILS` as GitHub secrets. Do NOT commit the key. Delete the key after grading.
3. Push to `main`: the workflow runs tests, validates Terraform, then redeploys the dashboard.
   Screenshot a green run for the report.

### 6. Scalability evidence
- **Spark:** `PROJECT=$PROJECT ./scripts/scaling_test.sh` runs the same job on 2, 4 and 6 workers and writes
  `scaling_results.csv`. Needs vCPU quota; use `WORKER_COUNTS="2 4"` if 6 fails. Then `python3 scripts/plot_results.py`
  gives `spark_scaling.png` for the report. Also screenshot the autoscaling cluster growing on the full run.
- **Dashboard:** `python3 scripts/load_test.py --url https://YOUR-URL` ramps 5 -> 25 -> 60 threads on the public login page (add `--cookie` with your browser session cookie to hit the protected API).
  Then `python3 scripts/plot_results.py` gives `dashboard_load_test.png`. Screenshot the Cloud Monitoring dashboard
  showing container instances increasing.

### 7. Monitoring and alert
- Dashboard: Cloud Monitoring -> Dashboards -> "Taxi Big Data - key metrics".
- Alert: "Dashboard high request rate" (more than 200 requests per minute). The load test triggers it and
  sends an email to `alert_email`. Screenshot the incident and the email.

### 8. Delete everything after grading
```
gcloud run services delete taxi-dashboard --region europe-west1
cd terraform && terraform destroy
```
Also delete the CI service account key and the project if you do not need it.

## Local testing (no cloud)
```
pip install pyspark pandas pyarrow numpy flask pytest
python3 spark/make_sample_data.py 300000 sample_data
python3 spark/analyze.py --input sample_data/trips.parquet --zones sample_data/zones.csv --output out/results
cd dashboard && python3 -m pytest -q
LOCAL_DEV=1 SECRET_KEY=x RESULTS_URI=../out/results FIREBASE_PROJECT_ID=x ALLOWED_EMAILS=you@gmail.com python3 app.py
```

CI/CD runs automatically on every push to main (see .github/workflows/deploy.yml).

The workflow needs the repository secrets listed in the CI/CD section.
