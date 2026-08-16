output "public_ip" {
  description = "Elastic IP — share this URL for the demo"
  value       = aws_eip.app.public_ip
}

output "ssh_command" {
  description = "SSH into the instance"
  value       = "ssh -i ~/.ssh/${var.key_name}.pem ubuntu@${aws_eip.app.public_ip}"
}

output "app_url" {
  description = "Demo URL"
  value       = "http://${aws_eip.app.public_ip}"
}
