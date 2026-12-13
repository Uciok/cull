# Observability lite: Prometheus + Grafana with the compose dashboards and alert (one source).
# No Loki/Alloy in the cluster; logs via `kubectl logs`.

locals {
  grafana_dir = "${path.module}/../../deploy/compose/grafana"
}

resource "helm_release" "prometheus" {
  name       = "prometheus"
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "prometheus"
  version    = "31.2.0"
  namespace  = kubernetes_namespace_v1.cull.metadata[0].name
  wait       = true
  timeout    = 300

  values = [file("${path.module}/values/prometheus.yaml")]
}

resource "helm_release" "grafana" {
  name       = "grafana"
  repository = "https://grafana-community.github.io/helm-charts"
  chart      = "grafana"
  version    = "15.0.0"
  namespace  = kubernetes_namespace_v1.cull.metadata[0].name
  wait       = true
  timeout    = 300

  values = [
    file("${path.module}/values/grafana.yaml"),
    yamlencode({
      service = { type = "LoadBalancer", port = var.grafana_port }
      dashboards = {
        cull = {
          przetwarzanie = { json = file("${local.grafana_dir}/dashboards/przetwarzanie.json") }
          decyzje       = { json = file("${local.grafana_dir}/dashboards/decyzje.json") }
        }
      }
      alerting = {
        "stuck.yaml" = yamldecode(file("${local.grafana_dir}/provisioning/alerting/stuck.yaml"))
      }
    }),
  ]

  depends_on = [helm_release.prometheus]
}
