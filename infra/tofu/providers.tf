# The k3s API forwarded by Lima to the Mac; the kubeconfig is written by Ansible.
provider "kubernetes" {
  config_path = var.kubeconfig
}

provider "helm" {
  kubernetes = {
    config_path = var.kubeconfig
  }
}
