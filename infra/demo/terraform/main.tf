# Public demo with generated data, in its own project. It has no access to any
# project that holds personal records.
terraform {
  required_version = ">= 1.10.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "8.10.0"
    }
  }
  backend "local" {}
}

variable "project_id" {
  type        = string
  description = "Existing project used only for the demo."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]*-demo(-[a-z0-9]+)?$", var.project_id))
    error_message = "Use a separate project whose name marks it as a demo."
  }
}

variable "billing_account" {
  type        = string
  description = "Billing account linked to the demo project. Keep it out of the repository."
}

variable "alert_email" {
  type        = string
  default     = null
  description = "Address for failure alerts. Keep it out of the repository; leave empty for no alerts."
}

variable "image" {
  type        = string
  default     = null
  description = "Demo image pinned by digest. Leave empty for the first apply, which creates the registry."
  validation {
    condition     = var.image == null || can(regex("^europe-west1-docker\\.pkg\\.dev/[a-z0-9-]+/demo/web@sha256:[0-9a-f]{64}$", var.image))
    error_message = "Supply an image from the demo registry pinned by sha256 digest."
  }
}

locals {
  region = "europe-west1"
  run    = var.image == null ? 0 : 1
}

provider "google" {
  project               = var.project_id
  region                = local.region
  billing_project       = var.project_id
  user_project_override = true
}

resource "google_project_service" "required" {
  for_each = toset([
    "artifactregistry.googleapis.com", "billingbudgets.googleapis.com", "cloudresourcemanager.googleapis.com",
    "cloudscheduler.googleapis.com", "iam.googleapis.com", "monitoring.googleapis.com", "run.googleapis.com", "storage.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

data "google_project" "demo" {}

# This budget only sends alerts. The Cloud Run spend cap is a separate budget,
# created in the console because this provider version does not support caps.
resource "google_billing_budget" "alert" {
  billing_account = var.billing_account
  display_name    = "wearables-demo alert"
  budget_filter {
    projects               = ["projects/${data.google_project.demo.number}"]
    calendar_period        = "MONTH"
    credit_types_treatment = "EXCLUDE_ALL_CREDITS"
  }
  amount {
    specified_amount {
      currency_code = "EUR"
      units         = "5"
    }
  }
  dynamic "threshold_rules" {
    for_each = [0.2, 0.5, 1.0]
    content {
      threshold_percent = threshold_rules.value
    }
  }
  depends_on = [google_project_service.required]
}

resource "google_artifact_registry_repository" "demo" {
  location      = local.region
  repository_id = "demo"
  format        = "DOCKER"
  description   = "Public demo image"
  depends_on    = [google_project_service.required]
}

resource "google_storage_bucket" "data" {
  name                        = "${var.project_id}-data"
  location                    = local.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  versioning {
    enabled = true
  }
  lifecycle_rule {
    condition {
      num_newer_versions = 7
    }
    action {
      type = "Delete"
    }
  }
  depends_on = [google_project_service.required]
}

resource "google_service_account" "demo" {
  for_each = {
    web       = "Demo website, reads generated data"
    job       = "Demo forecast job, replaces generated data"
    scheduler = "Starts the demo forecast job"
  }
  account_id   = "demo-${each.key}"
  display_name = each.value
  depends_on   = [google_project_service.required]
}

resource "google_storage_bucket_iam_member" "data" {
  for_each = { web = "roles/storage.objectViewer", job = "roles/storage.objectUser" }
  bucket   = google_storage_bucket.data.name
  role     = each.value
  member   = "serviceAccount:${google_service_account.demo[each.key].email}"
}

resource "google_cloud_run_v2_service" "web" {
  count                = local.run
  name                 = "wearables-demo"
  location             = local.region
  ingress              = "INGRESS_TRAFFIC_ALL"
  invoker_iam_disabled = false
  deletion_protection  = false

  template {
    service_account                  = google_service_account.demo["web"].email
    timeout                          = "30s"
    max_instance_request_concurrency = 20
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }
    containers {
      image = var.image
      env {
        name  = "DEMO_BUCKET"
        value = google_storage_bucket.data.name
      }
      ports {
        container_port = 8080
      }
      resources {
        limits            = { cpu = "1", memory = "512Mi" }
        cpu_idle          = true
        startup_cpu_boost = true
      }
    }
  }
}

# The demo is public on purpose. It serves generated records only.
resource "google_cloud_run_v2_service_iam_member" "public" {
  count    = local.run
  location = local.region
  name     = google_cloud_run_v2_service.web[0].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_job" "forecast" {
  count               = local.run
  name                = "wearables-demo-forecast"
  location            = local.region
  deletion_protection = false

  template {
    task_count  = 1
    parallelism = 1
    template {
      service_account = google_service_account.demo["job"].email
      timeout         = "180s"
      max_retries     = 1
      containers {
        image   = var.image
        command = ["python", "-m", "portfolio_demo.hosted_job"]
        env {
          name  = "DEMO_BUCKET"
          value = google_storage_bucket.data.name
        }
        resources {
          limits = { cpu = "1", memory = "512Mi" }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_job_iam_member" "scheduler" {
  count    = local.run
  location = local.region
  name     = google_cloud_run_v2_job.forecast[0].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.demo["scheduler"].email}"
}

resource "google_cloud_scheduler_job" "daily" {
  count            = local.run
  region           = local.region
  name             = "wearables-demo-daily"
  schedule         = "0 10 * * *"
  time_zone        = "Europe/Rome"
  attempt_deadline = "30s"
  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${local.region}/jobs/${google_cloud_run_v2_job.forecast[0].name}:run"
    body        = base64encode("{}")
    headers     = { "Content-Type" = "application/json" }
    oauth_token {
      service_account_email = google_service_account.demo["scheduler"].email
    }
  }
  depends_on = [google_project_service.required, google_cloud_run_v2_job_iam_member.scheduler]
}

output "url" {
  value = one(google_cloud_run_v2_service.web[*].uri)
}
