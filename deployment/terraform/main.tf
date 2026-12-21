terraform {
  required_version = ">= 1.5.0"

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
}

locals {
  required_apis = [
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudtrace.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "run.googleapis.com",
  ]
}

resource "google_project_service" "enabled_apis" {
  for_each           = toset(local.required_apis)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "frontend_repo" {
  location      = var.region
  repository_id = "${var.frontend_service_name}-repo"
  description   = "Container repository for the decoupled VoyageGate Cloud Run frontend tier"
  format        = "DOCKER"
  depends_on    = [google_project_service.enabled_apis]
}

# Least-privilege Service Account for Tier 2 Cloud Run Frontend:
# Only holds permission to invoke Tier 1 Vertex AI Agent Runtime (`roles/aiplatform.user`) + telemetry.
resource "google_service_account" "frontend_ui_sa" {
  account_id   = "${var.frontend_service_name}-sa"
  display_name = "VoyageGate Cloud Run Frontend Dashboard Service Account"
}

resource "google_project_iam_member" "frontend_invokes_agent_runtime" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.frontend_ui_sa.email}"
}

resource "google_project_iam_member" "frontend_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.frontend_ui_sa.email}"
}

resource "google_project_iam_member" "frontend_trace_agent" {
  project = var.project_id
  role    = "roles/cloudtrace.agent"
  member  = "serviceAccount:${google_service_account.frontend_ui_sa.email}"
}

resource "google_cloud_run_v2_service" "voyage_gate_frontend" {
  name     = var.frontend_service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.frontend_ui_sa.email

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances
    }

    containers {
      image = var.frontend_container_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_REGION"
        value = var.region
      }
      env {
        name  = "AGENT_RUNTIME_ID"
        value = var.agent_runtime_id
      }
      env {
        name  = "AGENT_APP_NAME"
        value = "voyage_gate"
      }

      startup_probe {
        http_get {
          path = "/health"
          port = 8080
        }
        initial_delay_seconds = 2
        period_seconds        = 5
        failure_threshold     = 10
      }
    }
  }

  depends_on = [
    google_project_service.enabled_apis,
    google_project_iam_member.frontend_invokes_agent_runtime,
    google_project_iam_member.frontend_log_writer,
    google_project_iam_member.frontend_trace_agent,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "public_invoker" {
  count    = var.allow_unauthenticated ? 1 : 0
  project  = google_cloud_run_v2_service.voyage_gate_frontend.project
  location = google_cloud_run_v2_service.voyage_gate_frontend.location
  name     = google_cloud_run_v2_service.voyage_gate_frontend.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}
