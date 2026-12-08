terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

# ---------------------------------------------------------------- APIs
resource "google_project_service" "apis" {
  for_each = toset([
    "compute.googleapis.com",
    "dataproc.googleapis.com",
    "storage.googleapis.com",
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "monitoring.googleapis.com",
    "logging.googleapis.com",
    "iam.googleapis.com",
  ])
  service            = each.key
  disable_on_destroy = false
}

# ---------------------------------------------------------------- Storage (raw data + results)
# Encrypted at rest by default (Google-managed keys). Public access is blocked.
resource "google_storage_bucket" "data" {
  name                        = "${var.project_id}-taxi-data"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true # so "terraform destroy" works after grading

  lifecycle_rule {
    condition {
      age = 30
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.apis]
}

# ---------------------------------------------------------------- IAM (least privilege)
resource "google_service_account" "dataproc" {
  account_id   = "dataproc-spark"
  display_name = "Dataproc cluster VMs"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "dashboard" {
  account_id   = "dashboard-run"
  display_name = "Cloud Run dashboard"
  depends_on   = [google_project_service.apis]
}

# Dataproc VMs: worker role + read/write only on our bucket
resource "google_project_iam_member" "dataproc_worker" {
  project = var.project_id
  role    = "roles/dataproc.worker"
  member  = "serviceAccount:${google_service_account.dataproc.email}"
}

resource "google_storage_bucket_iam_member" "dataproc_bucket" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.dataproc.email}"
}

# Dashboard: can only READ objects in the bucket and read its two secrets
resource "google_storage_bucket_iam_member" "dashboard_bucket" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.dashboard.email}"
}

resource "google_secret_manager_secret" "dashboard_password" {
  secret_id = "dashboard-password"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret" "flask_secret_key" {
  secret_id = "flask-secret-key"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "dashboard_password" {
  secret_id = google_secret_manager_secret.dashboard_password.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.dashboard.email}"
}

resource "google_secret_manager_secret_iam_member" "flask_secret_key" {
  secret_id = google_secret_manager_secret.flask_secret_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.dashboard.email}"
}

# ---------------------------------------------------------------- Dataproc (Spark) with autoscaling
resource "google_dataproc_autoscaling_policy" "spark" {
  policy_id = "taxi-autoscale"
  location  = var.region

  worker_config {
    min_instances = var.min_workers
    max_instances = var.max_workers
  }

  basic_algorithm {
    cooldown_period = "120s"
    yarn_config {
      graceful_decommission_timeout = "60s"
      scale_up_factor               = 1.0
      scale_down_factor             = 1.0
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_dataproc_cluster" "main" {
  count  = var.create_cluster ? 1 : 0
  name   = "taxi-cluster"
  region = var.region

  cluster_config {
    staging_bucket = google_storage_bucket.data.name

    gce_cluster_config {
      zone                   = var.zone
      service_account        = google_service_account.dataproc.email
      service_account_scopes = ["cloud-platform"]
    }

    master_config {
      num_instances = 1
      machine_type  = var.master_machine
      disk_config {
        boot_disk_size_gb = 50
      }
    }

    worker_config {
      num_instances = var.min_workers
      machine_type  = var.worker_machine
      disk_config {
        boot_disk_size_gb = 50
      }
    }

    software_config {
      image_version = "2.2-debian12"
    }

    autoscaling_config {
      policy_uri = google_dataproc_autoscaling_policy.spark.name
    }
  }

  depends_on = [
    google_project_iam_member.dataproc_worker,
    google_storage_bucket_iam_member.dataproc_bucket,
  ]
}

# ---------------------------------------------------------------- Monitoring
resource "google_monitoring_notification_channel" "email" {
  display_name = "Team email"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }
  depends_on = [google_project_service.apis]
}

# Alert: too many requests per minute on the dashboard (the load test will trigger it)
resource "google_monitoring_alert_policy" "high_traffic" {
  display_name = "Dashboard high request rate"
  combiner     = "OR"

  conditions {
    display_name = "Requests per minute above threshold"
    condition_threshold {
      filter          = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${var.dashboard_service}\" AND metric.type = \"run.googleapis.com/request_count\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.alert_request_threshold
      duration        = "0s"
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.email.id]
  depends_on            = [google_project_service.apis]
}

resource "google_monitoring_dashboard" "main" {
  dashboard_json = jsonencode({
    displayName = "Taxi Big Data - key metrics"
    gridLayout = {
      columns = 2
      widgets = [
        {
          title = "Dashboard requests per second"
          xyChart = {
            dataSets = [{
              plotType = "LINE"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${var.dashboard_service}\" AND metric.type=\"run.googleapis.com/request_count\""
                  aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_RATE", crossSeriesReducer = "REDUCE_SUM" }
                }
              }
            }]
          }
        },
        {
          title = "Dashboard latency p95 (ms)"
          xyChart = {
            dataSets = [{
              plotType = "LINE"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${var.dashboard_service}\" AND metric.type=\"run.googleapis.com/request_latencies\""
                  aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_PERCENTILE_95", crossSeriesReducer = "REDUCE_MAX" }
                }
              }
            }]
          }
        },
        {
          title = "Cloud Run container instances (autoscaling)"
          xyChart = {
            dataSets = [{
              plotType = "LINE"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${var.dashboard_service}\" AND metric.type=\"run.googleapis.com/container/instance_count\""
                  aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_MAX", crossSeriesReducer = "REDUCE_SUM" }
                }
              }
            }]
          }
        },
        {
          title = "Dataproc cluster VM CPU utilization"
          xyChart = {
            dataSets = [{
              plotType = "LINE"
              timeSeriesQuery = {
                timeSeriesFilter = {
                  filter      = "resource.type=\"gce_instance\" AND metric.type=\"compute.googleapis.com/instance/cpu/utilization\" AND metadata.user_labels.\"goog-dataproc-cluster-name\"=\"taxi-cluster\""
                  aggregation = { alignmentPeriod = "60s", perSeriesAligner = "ALIGN_MEAN", crossSeriesReducer = "REDUCE_MEAN" }
                }
              }
            }]
          }
        },
      ]
    }
  })
  depends_on = [google_project_service.apis]
}
