---
baseline_commit: NO_VCS
---

# Story 5.2: Terraform — EC2 Deploy

Status: done

## Story

As a developer,
I want Terraform to provision an EC2 instance with Docker installed,
so that I can deploy the Docker Compose stack to AWS with a single `terraform apply` + `deploy.sh`.

## Acceptance Criteria

1. `infra/main.tf` provisions: EC2 instance (Ubuntu 24.04 LTS), security group (ports 22 + 80 inbound), Elastic IP.
2. `infra/variables.tf` exposes: `aws_region` (default `ca-central-1`), `instance_type` (default `t3.medium`), `key_name` (required).
3. `infra/outputs.tf` outputs: `public_ip`, `ssh_command`, `app_url`.
4. `infra/user-data.sh` installs Docker CE + Docker Compose plugin on first boot; creates `/opt/cubcadet` owned by `ubuntu`.
5. Root EBS volume is 30 GB gp3 (Docker images + qdrant_data + MySQL data).
6. `scripts/deploy.sh` rsyncs the repo (excluding secrets, venv, raw data), rsyncs `qdrant_data/`, copies `.env`, then runs `docker compose up -d` on the remote.
7. After `terraform apply` + `DEPLOY_HOST=<ip> KEY=<pem> ./scripts/deploy.sh`, the app is reachable at `http://<elastic-ip>`.

## Tasks / Subtasks

- [x] Write `infra/main.tf` — provider, SG, AMI data source, EC2 instance, EIP
- [x] Write `infra/variables.tf`
- [x] Write `infra/outputs.tf`
- [x] Write `infra/user-data.sh` — Docker install bootstrap
- [x] Write `scripts/deploy.sh` — rsync + remote compose up
- [ ] `terraform init && terraform apply` — provision EC2
- [ ] Run `./scripts/deploy.sh` — ship code + start stack
- [ ] Verify `http://<elastic-ip>` serves the Gradio UI

## Dev Notes

**Deploy sequence:**
```bash
cd infra
terraform init
terraform apply -var="key_name=<your-key-pair-name>"
# note the public_ip from outputs

cd ..
DEPLOY_HOST=<public_ip> KEY=~/.ssh/<your-key>.pem ./scripts/deploy.sh
```

**MySQL data:** The compose MySQL container starts empty. Run alembic migrations then restore a dump:
```bash
# local dump
mysqldump -u root cubcadet > cubcadet.sql
scp -i $KEY cubcadet.sql ubuntu@$DEPLOY_HOST:/opt/cubcadet/

# on remote
docker compose exec -T mysql mysql -u root -pcubcadet_dev cubcadet < /opt/cubcadet/cubcadet.sql
```

**Fargate upgrade path:** The same Docker image works in ECS. Swap the EC2 + Compose stack for: ECR (image registry), ECS Fargate task definitions (api + ui), ALB with path routing, RDS MySQL, Qdrant Cloud or EFS-backed Qdrant container. Terraform additions are straightforward since the image contract is already defined.

**Region:** `ca-central-1` chosen for Cub Cadet Canada demo audience (lower latency).
