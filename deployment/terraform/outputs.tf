output "frontend_cloud_run_url" {
  description = "Deployed Tier 2 VoyageGate Web Dashboard URL on Cloud Run"
  value       = google_cloud_run_v2_service.voyage_gate_frontend.uri
}

output "frontend_artifact_registry_repo" {
  description = "Artifact Registry Docker repository path for the frontend image"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.frontend_repo.repository_id}"
}

output "frontend_service_account_email" {
  description = "Least-privilege service account used by Cloud Run to invoke Agent Runtime"
  value       = google_service_account.frontend_ui_sa.email
}
