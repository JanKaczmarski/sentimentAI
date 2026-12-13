locals {
  is_arm = can(regex("^(t4g|a1|c6g|c7g|m6g|m7g|r6g|r7g)\\.", var.instance_type))
  arch   = local.is_arm ? "arm64" : "amd64"

  create_key_pair = var.ssh_public_key != "" || var.ssh_public_key_path != ""
  public_ip       = var.allocate_eip ? aws_eip.service[0].public_ip : aws_instance.service.public_ip
  sslip_domain    = "${replace(local.public_ip, ".", "-")}.sslip.io"
  site_address    = var.domain_name != "" ? var.domain_name : local.sslip_domain
}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-${local.arch}-server-*"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }

  filter {
    name   = "root-device-type"
    values = ["ebs"]
  }
}

resource "aws_security_group" "service" {
  name        = "${var.project_name}-sg"
  description = "Expose only the reverse proxy (80/443) and optional restricted SSH; keep app, Postgres, Qdrant, and monitoring private."
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTPS (Caddy API-key reverse proxy)"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = var.allowed_api_cidrs
  }

  ingress {
    description = "HTTP (Lets Encrypt ACME challenge and redirect to HTTPS)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.allowed_api_cidrs
  }

  dynamic "ingress" {
    for_each = length(var.allowed_ssh_cidrs) > 0 ? [1] : []
    content {
      description = "Restricted SSH administration"
      from_port   = 22
      to_port     = 22
      protocol    = "tcp"
      cidr_blocks = var.allowed_ssh_cidrs
    }
  }

  egress {
    description = "Outbound internet for Cyfronet LLM Lab, Docker registries, apt, and Lets Encrypt"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-sg"
  }
}

data "aws_iam_policy_document" "ec2_assume_role" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ec2" {
  name               = "${var.project_name}-ec2-role"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume_role.json
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "ec2" {
  name = "${var.project_name}-ec2-profile"
  role = aws_iam_role.ec2.name
}

resource "aws_key_pair" "deployer" {
  count = local.create_key_pair ? 1 : 0

  key_name   = "${var.project_name}-deployer"
  public_key = var.ssh_public_key != "" ? var.ssh_public_key : trimspace(file(pathexpand(var.ssh_public_key_path)))
}

resource "aws_instance" "service" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = var.instance_type
  subnet_id                   = data.aws_subnets.default.ids[0]
  vpc_security_group_ids      = [aws_security_group.service.id]
  iam_instance_profile        = aws_iam_instance_profile.ec2.name
  key_name                    = local.create_key_pair ? aws_key_pair.deployer[0].key_name : null
  associate_public_ip_address = true

  user_data = templatefile("${path.module}/templates/cloud-init.yaml.tftpl", {
    swap_size_gb = var.swap_size_gb
    project_name = var.project_name
  })
  user_data_replace_on_change = false

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_size_gb
    encrypted             = true
    delete_on_termination = var.delete_ebs_on_termination
  }

  tags = {
    Name = "${var.project_name}-host"
  }

  lifecycle {
    ignore_changes = [ami]
  }
}

resource "aws_eip" "service" {
  count = var.allocate_eip ? 1 : 0

  domain   = "vpc"
  instance = aws_instance.service.id

  tags = {
    Name = "${var.project_name}-eip"
  }
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.github_deploy_repo != "" ? 1 : 0

  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  thumbprint_list = [
    "6938fd4d98bab03faadb97b34396831e3780aea1",
    "1c58a3a8518e8759bf075b76b750d4f2df264fcd",
  ]
}

data "aws_iam_policy_document" "github_deploy_assume_role" {
  count = var.github_deploy_repo != "" ? 1 : 0

  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github[0].arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [for branch in var.github_deploy_branches : "repo:${var.github_deploy_repo}:ref:refs/heads/${branch}"]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  count = var.github_deploy_repo != "" ? 1 : 0

  name               = "${var.project_name}-github-deploy-role"
  assume_role_policy = data.aws_iam_policy_document.github_deploy_assume_role[0].json
}

data "aws_iam_policy_document" "github_deploy_ssm" {
  count = var.github_deploy_repo != "" ? 1 : 0

  statement {
    sid     = "AllowSendCommandToServiceInstance"
    actions = ["ssm:SendCommand"]
    resources = [
      aws_instance.service.arn,
      "arn:aws:ssm:${var.aws_region}::document/AWS-RunShellScript",
    ]
  }

  statement {
    sid       = "AllowReadCommandStatus"
    actions   = ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_deploy_ssm" {
  count = var.github_deploy_repo != "" ? 1 : 0

  name   = "${var.project_name}-github-deploy-ssm"
  role   = aws_iam_role.github_deploy[0].id
  policy = data.aws_iam_policy_document.github_deploy_ssm[0].json
}
