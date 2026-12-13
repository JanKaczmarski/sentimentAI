variable "aws_region" {
  description = "AWS region for the EC2 host (eu-central-1 is closest to Poland and Cyfronet)."
  type        = string
  default     = "eu-central-1"
}

variable "project_name" {
  description = "Prefix used for naming AWS resources."
  type        = string
  default     = "sentiment-system"
}

variable "instance_type" {
  description = "EC2 instance type. Classic Free Tier: t3.micro (1 GB RAM). Recommended with credits: t3.small or ARM t4g.small (2 GB RAM)."
  type        = string
  default     = "t3.micro"
}

variable "root_volume_size_gb" {
  description = "EBS gp3 root volume size in GB. Keep at 25-30 GB to fit Docker image builds, Postgres, Qdrant, sentimentAI-data, and swap within the 30 GB Free Tier."
  type        = number
  default     = 30

  validation {
    condition     = var.root_volume_size_gb >= 20 && var.root_volume_size_gb <= 100
    error_message = "root_volume_size_gb must be between 20 and 100 GB."
  }
}

variable "delete_ebs_on_termination" {
  description = "Delete the EBS root volume when the instance is destroyed so terraform destroy leaves no paid orphaned storage."
  type        = bool
  default     = true
}

variable "swap_size_gb" {
  description = "Swap file size in GB created during cloud-init (important on 1-2 GB RAM instances)."
  type        = number
  default     = 4

  validation {
    condition     = var.swap_size_gb >= 0 && var.swap_size_gb <= 8
    error_message = "swap_size_gb must be between 0 and 8 GB."
  }
}

variable "ssh_public_key_path" {
  description = "Local path to an SSH public key to register as an EC2 key pair (empty string disables key pair creation; SSM Session Manager still works)."
  type        = string
  default     = "~/.ssh/id_ed25519.pub"
}

variable "ssh_public_key" {
  description = "Optional raw SSH public key content (takes precedence over ssh_public_key_path when set)."
  type        = string
  default     = ""
}

variable "allowed_ssh_cidrs" {
  description = "CIDR blocks allowed to connect on TCP/22 (e.g. [\"<your-ip>/32\"]). Leave empty to disable public SSH and use AWS SSM Session Manager."
  type        = list(string)
  default     = []
}

variable "allowed_api_cidrs" {
  description = "CIDR blocks allowed to reach the Caddy reverse proxy on ports 80/443."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "allocate_eip" {
  description = "Attach a stable Elastic IP to the EC2 instance (free while attached to a running instance under Free Tier IPv4 allowance; stop/destroy cleans it up)."
  type        = bool
  default     = true
}

variable "domain_name" {
  description = "Optional custom domain pointed at the EC2 public IP. If empty, outputs provide a ready-to-use <ip>.sslip.io domain for automatic HTTPS via Caddy."
  type        = string
  default     = ""
}

variable "github_deploy_repo" {
  description = "Optional GitHub repository (owner/name) allowed to trigger keyless AWS SSM deployments via GitHub Actions OIDC. Leave empty to skip creating OIDC/IAM deploy resources."
  type        = string
  default     = ""
}

variable "github_deploy_branches" {
  description = "Branch names allowed to assume the GitHub Actions OIDC deploy role."
  type        = list(string)
  default     = ["main"]
}
