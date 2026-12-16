output "fqdn" {
  value = azurerm_public_ip.ip.fqdn
}

output "public_ip" {
  value = azurerm_public_ip.ip.ip_address
}

output "resource_group" {
  value = azurerm_resource_group.rg.name
}

output "admin_username" {
  value = var.admin_username
}
