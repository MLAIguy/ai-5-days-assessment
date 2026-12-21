variable "project_id" {
  description = "Google Cloud Project ID"
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run and Artifact Registry"
  type        = string
  default     = "us-central1"
}

variable "service_name" {
  description = "Cloud Run service name"
  type        = string
  default     = "voyage-gate"
}

variable "container_image" {
  description = "Container image URI in Artifact Registry"
  type        = string
}

variable "model_name" {
  description = "Gemini model served via Vertex AI"
  type        = string
  default     = "gemini-4-hydrogen"
}

variable "min_instances" {
  description = "Minimum warm instances"
  type        = number
  default     = 0
}

variable "max_instances" {
  description = "Maximum autoscaling instances"
  type        = number
  default     = 10
}

variable "allow_unauthenticated" {
  description = "Whether to grant public unauthenticated access to the Web UI"
  type        = bool
  default     = false
}
