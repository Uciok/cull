output "urls" {
  description = "Where the demo is reachable on the Mac (127.0.0.1 only)."
  value = {
    ui      = "http://127.0.0.1:${var.ui_port}"
    grafana = "http://127.0.0.1:${var.grafana_port}"
  }
}
