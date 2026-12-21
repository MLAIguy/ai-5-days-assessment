output "cloud_run_service_url" {
  description = "Deployed VoyageGate Web UI & API URL"
  value       = google_cloud_run_v2_service.voyage_gate.uri
}

output "artifact_registry_repository" {
  description = "Artifact Registry Docker repository path"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.voyage_gate.repository_id}"
}

output "service_account_email" {
  description = "Least-privilege runtime service account"
  value       = google_service_account.agent_runtime_sa.email
}
