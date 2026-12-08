output "bucket" {
  value = google_storage_bucket.data.name
}

output "dashboard_service_account" {
  value = google_service_account.dashboard.email
}

output "dataproc_cluster" {
  value = var.create_cluster ? google_dataproc_cluster.main[0].name : "not created"
}
