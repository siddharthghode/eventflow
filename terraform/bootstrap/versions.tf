terraform {
  required_version = ">= 1.10.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.95"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = merge(
      {
        Project     = "eventflow"
        ManagedBy   = "terraform"
        Component   = "terraform-bootstrap"
        Environment = var.environment
      },
      var.tags
    )
  }
}
