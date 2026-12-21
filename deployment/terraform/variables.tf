variable "project_id" {
  description = "Google Cloud Project ID"
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run and Vertex AI Agent Runtime"
  type        = string
  default     = "us-central1"
}

variable "frontend_service_name" {
  description = "Cloud Run service name for Tier 2 Web Dashboard"
  type        = string
  default     = "voyage-gate-ui"
}

variable "frontend_container_image" {
  description = "Artifact Registry image URI built from frontend/Dockerfile"
  type        = string
}

variable "agent_runtime_id" {
  description = "Full Vertex AI Agent Runtime resource name (projects/.../locations/.../reasoningEngines/...)"
  type        = string
}

variable "min_instances" {
  description = "Minimum warm Cloud Run instances"
  type        = number
  default     = 0
}

variable "max_instances" {
  description = "Maximum autoscaling Cloud Run instances"
  type        = number
  default     = 10
}

variable "allow_unauthenticated" {
  description = "Whether to grant public unauthenticated access to the Cloud Run Web Dashboard"
  type        = bool
  default     = false
}
