variable "subscription_id" {
  description = "Azure subscription id (az account show --query id -o tsv)"
  type        = string
}

variable "location" {
  type    = string
  default = "centralindia"
}

variable "name_prefix" {
  type    = string
  default = "bimaaudit"
}

variable "vm_size" {
  description = "2 vCPU / 8 GB: TrueForge + Python services + web + Redis + Caddy with headroom (B2ms had no capacity in Central India)"
  type        = string
  default     = "Standard_D2as_v5"
}

variable "admin_username" {
  type    = string
  default = "azureuser"
}

variable "ssh_public_key_path" {
  description = "Public key for SSH (deploy/deploy.sh creates deploy/.secrets/id_ed25519)"
  type        = string
  default     = "../.secrets/id_ed25519.pub"
}

variable "admin_cidrs" {
  description = "Addresses allowed to SSH, e.g. [\"203.0.113.7/32\"] (deploy.sh fills in your current IP)"
  type        = list(string)
}
