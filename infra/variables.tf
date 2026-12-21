variable "region" {
  description = "AWS region."
  type        = string
  default     = "us-east-1"
}

variable "name" {
  description = "Prefix for every resource name."
  type        = string
  default     = "fieldops"
}

variable "enabled" {
  description = "false scales the service to zero and removes the ALB and CloudFront (no hourly cost). The URL changes when re-enabled."
  type        = bool
  default     = true
}

variable "image_tag" {
  description = "ECR image tag to run (make deploy sets the git SHA)."
  type        = string
  default     = "latest-build"
}

variable "alarm_email" {
  description = "Email for the 5xx alarm and the budget alert. Passed at apply time; never committed."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Monthly budget alert threshold."
  type        = number
  default     = 40
}

variable "create_budget" {
  description = "Create the monthly budget alert (set false if the account already has one)."
  type        = bool
  default     = true
}
