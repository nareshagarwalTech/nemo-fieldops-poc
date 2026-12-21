terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
  # Local state on purpose: one person, one small stack. Keep terraform.tfstate out of git (see .gitignore).
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = "fieldops-copilot-poc"
      ManagedBy = "terraform"
      Data      = "synthetic"
    }
  }
}
