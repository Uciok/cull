variable "kubeconfig" {
  description = "Kubeconfig of the k3s demo cluster (written by infra/ansible)."
  type        = string
  default     = "../../out/k8s/kubeconfig"
}

variable "cull_image" {
  description = "cull image (api, worker, migrations), pinned by digest."
  type        = string
  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.cull_image))
    error_message = "Pin cull_image by digest (repo@sha256:...)."
  }
}

variable "ui_image" {
  description = "cull-ui image, pinned by digest."
  type        = string
  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.ui_image))
    error_message = "Pin ui_image by digest (repo@sha256:...)."
  }
}

variable "ui_port" {
  description = "UI port on the Mac's 127.0.0.1 (compose uses 8080)."
  type        = number
  default     = 18080
}

variable "grafana_port" {
  description = "Grafana port on the Mac's 127.0.0.1 (compose uses 3000)."
  type        = number
  default     = 13000
}
