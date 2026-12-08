variable "project_id" {
  type        = string
  description = "Google Cloud project ID"
}

variable "region" {
  type    = string
  default = "europe-west1"
}

variable "zone" {
  type    = string
  default = "europe-west1-b"
}

variable "alert_email" {
  type        = string
  description = "Email that receives monitoring alerts"
}

variable "create_cluster" {
  type        = bool
  default     = true
  description = "Set to false to skip the Dataproc cluster (saves credits when not testing)"
}

variable "master_machine" {
  type    = string
  default = "e2-standard-2"
}

variable "worker_machine" {
  type    = string
  default = "e2-standard-2"
}

variable "min_workers" {
  type    = number
  default = 2
}

variable "max_workers" {
  type        = number
  default     = 4
  description = "Autoscaling upper limit. Check your vCPU quota before raising it."
}

variable "dashboard_service" {
  type    = string
  default = "taxi-dashboard"
}

variable "alert_request_threshold" {
  type        = number
  default     = 200
  description = "Alert when the dashboard gets more than this many requests per minute"
}
