variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "ca-central-1"
}

variable "instance_type" {
  description = "EC2 instance type (t3.medium = 2 vCPU / 4 GB, suitable for fastembed + Qdrant)"
  type        = string
  default     = "t3.medium"
}

variable "key_name" {
  description = "Name of an existing EC2 key pair for SSH access"
  type        = string
}

variable "app_name" {
  type    = string
  default = "cubcadet"
}
