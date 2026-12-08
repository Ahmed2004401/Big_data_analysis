# Report and demo checklist (SET 472)

Use this to fill in the 8-12 page report. Replace the brackets with your own real results and screenshots.

## Report outline (matches the brief)
1. Cover page: title, team names and IDs
2. Problem statement and target users
   - Large trip datasets are too big to analyse on one laptop; city planners and taxi companies want
     busy hours, popular routes and fares. Spark on a managed cluster does this in minutes.
3. Architecture diagram: redraw the diagram from README.md in draw.io (front end, back end, services, network)
4. Service and deployment model with justification
   - Dataproc (PaaS): managed Spark, no manual Hadoop setup. Cloud Run (PaaS/serverless): no servers to manage.
     Cloud Storage: object storage. Deployment model: public cloud (Google Cloud), chosen for free credits and Dataproc.
5. Security (screenshots): login page, HTTPS padlock, IAM page showing the two service accounts and their roles,
   Secret Manager page, bucket with public access prevention enforced
6. Scaling (screenshots + graphs): spark_scaling.png, dashboard_load_test.png, Dataproc autoscaling worker count,
   Cloud Run instance count
7. Monitoring (screenshots): Monitoring dashboard, alert policy, alert incident/email
8. Automation: Terraform files, GitHub Actions green run
9. Monthly cost estimate (use the Google Cloud Pricing Calculator and put in the link/screenshot)
   - Dataproc cluster hours per month (e.g. the hours you actually need), Cloud Storage GB, Cloud Run requests,
     Secret Manager versions, Monitoring. Check each number in the calculator; do not copy prices from here.
   - How to reduce: delete the cluster when idle (or use ephemeral clusters / Dataproc Serverless), use preemptible
     secondary workers, lifecycle rule on the bucket, Cloud Run scale to zero, store results in Parquet.
10. Challenges and lessons learned: write your real ones (quota limits, schema problems, cluster cost, IAM errors...)
11. Each member's contribution table

## Demo script (10 minutes)
1. (1 min) Open the public URL, log in, show charts
2. (2 min) Architecture slide + Google Cloud console (Storage bucket, Dataproc cluster, Cloud Run)
3. (2 min) Spark job: show code and a finished job in the Dataproc console
4. (2 min) Load test graph, autoscaling, Monitoring dashboard, show/trigger the alert
5. (1 min) Terraform files and the GitHub Actions run (push a small change if time allows)
6. (1 min) Security: IAM roles, secrets, HTTPS
7. (1 min) Cost estimate and lessons learned

Every member should own one part and be able to answer questions about it:
Spark job / dashboard and login / IAM and secrets / Terraform and CI-CD / monitoring and load tests / report and cost.
