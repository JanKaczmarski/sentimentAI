output "instance_id" {
  description = "EC2 instance identifier."
  value       = aws_instance.service.id
}

output "public_ip" {
  description = "Public IPv4 address of the EC2 host."
  value       = local.public_ip
}

output "site_address" {
  description = "Value to put into SITE_ADDRESS in .env on the EC2 host for automatic Caddy HTTPS."
  value       = local.site_address
}

output "service_url" {
  description = "HTTPS URL of the API-key-protected reverse proxy."
  value       = "https://${local.site_address}"
}

output "ssh_command" {
  description = "Direct SSH command (requires allowed_ssh_cidrs and an SSH key pair)."
  value       = aws_instance.service.key_name != null && length(var.allowed_ssh_cidrs) > 0 ? "ssh ubuntu@${local.public_ip}" : "SSH disabled; use ssm_command or set allowed_ssh_cidrs."
}

output "ssm_command" {
  description = "Keyless shell command via AWS Systems Manager Session Manager."
  value       = "aws ssm start-session --region ${var.aws_region} --target ${aws_instance.service.id}"
}

output "github_deploy_role_arn" {
  description = "IAM role ARN to store as AWS_DEPLOY_ROLE_ARN in GitHub Actions secrets when github_deploy_repo is set."
  value       = var.github_deploy_repo != "" ? aws_iam_role.github_deploy[0].arn : "Set github_deploy_repo to create the GitHub OIDC deploy role."
}
