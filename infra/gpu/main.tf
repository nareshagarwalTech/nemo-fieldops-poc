# The GPU serving session (docs/GPU_SESSION.md). One machine, its own state, gone after a few hours.
# Nothing here is applied without Naresh's "go" for that session.
#
# Safety: no inbound port at all (you reach it through Session Manager), the machine shuts itself down after
# `max_hours`, and a shutdown terminates it and deletes its disk.
terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
}

provider "aws" {
  region = "us-east-2"
  default_tags {
    tags = { Project = "exceptiondesk-gpu-session", ManagedBy = "terraform", Data = "synthetic" }
  }
}

variable "instance_type" {
  description = "One L40S with 48 GB. NVIDIA lists it as verified for this model in W4A16 on one GPU."
  type        = string
  default     = "g6e.2xlarge"
}

variable "max_hours" {
  type    = number
  default = 3
  validation {
    condition     = var.max_hours > 0 && var.max_hours <= 3
    error_message = "A session is at most 3 hours (docs/MASTER_PROMPT_V3.md, section 7)."
  }
}

variable "nvidia_key_secret" {
  description = "Name of the Secrets Manager secret that holds the NVIDIA key. The machine reads it at run time."
  type        = string
}

data "aws_ssm_parameter" "ami" {
  name = "/aws/service/deeplearning/ami/x86_64/base-oss-nvidia-driver-gpu-ubuntu-24.04/latest/ami-id"
}

data "aws_secretsmanager_secret" "nvidia" {
  name = var.nvidia_key_secret
}

data "aws_vpc" "default" {
  default = true
}

resource "aws_security_group" "gpu" {
  name_prefix = "gpu-session-"
  description = "GPU session: nothing in, HTTPS and DNS out"
  vpc_id      = data.aws_vpc.default.id
  egress {
    description = "Container images, model weights, Session Manager"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    description = "Ubuntu packages"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# Scripts and prompts go in through this bucket and results come out. It is deleted with everything else.
resource "aws_s3_bucket" "session" {
  bucket_prefix = "exceptiondesk-gpu-session-"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "session" {
  bucket                  = aws_s3_bucket.session.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "input" {
  for_each = {
    "serve.sh"         = "${path.module}/../../eval/lab/serving/serve.sh"
    "load.py"          = "${path.module}/../../eval/lab/serving/load.py"
    "measure.sh"       = "${path.module}/../../eval/lab/serving/measure.sh"
    "prompts.jsonl.gz" = "${path.module}/../../data/recordings/serving_prompts.jsonl.gz"
  }
  bucket      = aws_s3_bucket.session.id
  key         = each.key
  source      = each.value
  source_hash = filemd5(each.value)
}

resource "aws_iam_role" "gpu" {
  name_prefix = "gpu-session-"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.gpu.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "key" {
  role = aws_iam_role.gpu.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "secretsmanager:GetSecretValue", Resource = data.aws_secretsmanager_secret.nvidia.arn },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = "${aws_s3_bucket.session.arn}/*" },
      { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.session.arn }
    ]
  })
}

resource "aws_iam_instance_profile" "gpu" {
  name_prefix = "gpu-session-"
  role        = aws_iam_role.gpu.name
}

resource "aws_instance" "gpu" {
  ami                                  = data.aws_ssm_parameter.ami.value
  instance_type                        = var.instance_type
  iam_instance_profile                 = aws_iam_instance_profile.gpu.name
  vpc_security_group_ids               = [aws_security_group.gpu.id]
  associate_public_ip_address          = true # outbound only; a NAT gateway would cost more than it protects here
  instance_initiated_shutdown_behavior = "terminate"
  metadata_options {
    http_tokens = "required"
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 200
    throughput            = 500
    iops                  = 4000
    encrypted             = true
    delete_on_termination = true
  }
  # The timer is set first, before anything that can fail.
  user_data = <<-EOT
    #!/bin/bash
    shutdown -h +${var.max_hours * 60} "GPU session time limit"
    mkdir -p /opt/session/results && chown -R ubuntu /opt/session
    echo '${var.nvidia_key_secret}' > /opt/session/secret-name
    echo '${aws_s3_bucket.session.id}' > /opt/session/bucket
  EOT
  tags      = { Name = "exceptiondesk-gpu-session" }
}

output "bucket" {
  value = aws_s3_bucket.session.id
}

output "instance_id" {
  value = aws_instance.gpu.id
}
