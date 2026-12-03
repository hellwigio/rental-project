terraform {
  required_version = ">= 1.6.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.100"
    }
  }
}

provider "aws" {
  region = "eu-north-1"
  default_tags {
    tags = { Project = "rental-project" }
  }
}

variable "subnet_id" {
  type        = string
  description = "Existing public subnet with a route to an internet gateway in Stockholm."
}

locals {
  hostname = "${replace(aws_eip.app.public_ip, ".", "-")}.nip.io"
}

variable "key_name" {
  type        = string
  description = "Existing EC2 key pair in Stockholm."
}

variable "admin_ipv4" {
  type        = string
  description = "Single IPv4 address allowed to use SSH."
  validation {
    condition     = can(cidrnetmask("${var.admin_ipv4}/32"))
    error_message = "Supply an IPv4 address without a prefix."
  }
}

variable "instance_profile_name" {
  type        = string
  default     = null
  description = "IAM instance profile name for AWS SSM management."
}

variable "release_tag" {
  type        = string
  default     = "main"
  description = "Git tag or branch deployed on initial server bootstrap."
  validation {
    condition     = can(regex("^[A-Za-z0-9._-]+$", var.release_tag))
    error_message = "Release tag may contain only letters, digits, dots, underscores, and hyphens."
  }
}

data "aws_subnet" "app" {
  id = var.subnet_id
}

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_security_group" "app" {
  name_prefix = "rental-"
  vpc_id      = data.aws_subnet.app.vpc_id
  dynamic "ingress" {
    for_each = toset([80, 443])
    content {
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["${var.admin_ipv4}/32"]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "app" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = "t3.small"
  subnet_id                   = var.subnet_id
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.app.id]
  key_name                    = var.key_name
  iam_instance_profile        = var.instance_profile_name
  user_data                   = templatefile("${path.module}/bootstrap.sh.tftpl", { domain = local.hostname, release_tag = var.release_tag })
  tags                        = { Name = "rental-project" }
  metadata_options {
    http_tokens = "required"
  }
  credit_specification {
    cpu_credits = "standard"
  }
  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [ami, user_data]
  }
}

resource "aws_eip" "app" {
  domain = "vpc"
}

resource "aws_eip_association" "app" {
  allocation_id = aws_eip.app.id
  instance_id   = aws_instance.app.id
}

output "instance_id" {
  value = aws_instance.app.id
}

output "public_ipv4" {
  value = aws_eip.app.public_ip
}

output "base_url" {
  value = "https://${local.hostname}"
}

output "catalog_url" {
  value = "https://${local.hostname}/api/listings/"
}
