output "url" {
  description = "Live URL (CloudFront). Empty while enabled = false."
  value       = var.enabled ? "https://${aws_cloudfront_distribution.app[0].domain_name}" : ""
}

output "ecr_repository_url" {
  value = aws_ecr_repository.app.repository_url
}

output "cluster" {
  value = aws_ecs_cluster.main.name
}

output "service" {
  value = aws_ecs_service.app.name
}

output "secrets_to_fill" {
  description = "Paste these values in the AWS console (Secrets Manager). Never through Terraform or chat."
  value = [
    aws_secretsmanager_secret.nvidia_api_key.name,
    aws_secretsmanager_secret.access_code.name,
    aws_secretsmanager_secret.session_key.name,
  ]
}

output "account_id" {
  value = data.aws_caller_identity.me.account_id
}
