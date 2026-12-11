# What runs in the k3s demo cluster (ADR 0012). The VM and k3s come from Lima and Ansible.

resource "kubernetes_namespace_v1" "cull" {
  metadata {
    name = "cull"
  }
}

# Generated per cluster, never stored in the repo. URL-safe (it goes into CULL_DATABASE_URL).
resource "random_password" "postgres" {
  length  = 24
  special = false
}

resource "kubernetes_secret_v1" "postgres" {
  metadata {
    name      = "postgres"
    namespace = kubernetes_namespace_v1.cull.metadata[0].name
  }
  data = {
    password = random_password.postgres.result
  }
}

# Data services first: cull's migrate hook runs before cull's own resources exist.
resource "helm_release" "cull_data" {
  name      = "cull-data"
  chart     = "${path.module}/../../deploy/helm/cull-data"
  namespace = kubernetes_namespace_v1.cull.metadata[0].name
  wait      = true
  timeout   = 300

  depends_on = [kubernetes_secret_v1.postgres]
}

resource "helm_release" "cull" {
  name      = "cull"
  chart     = "${path.module}/../../deploy/helm/cull"
  namespace = kubernetes_namespace_v1.cull.metadata[0].name
  wait      = true
  timeout   = 300 # an image that cannot be pulled fails here, with a hint from `make k8s-deploy`

  values = [yamlencode({
    image      = { cull = var.cull_image, ui = var.ui_image }
    configToml = file("${path.module}/../../config.example.toml")
    ui         = { port = var.ui_port }
  })]

  depends_on = [helm_release.cull_data]
}
