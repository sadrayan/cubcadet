#!/usr/bin/env bash
# Bootstrap script — runs once on first EC2 boot.
# Installs Docker + Docker Compose plugin, then waits for the deploy script.
set -euo pipefail

apt-get update -q
apt-get install -y -q ca-certificates curl gnupg

# Docker official repo
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
chmod a+r /etc/apt/keyrings/docker.gpg

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  > /etc/apt/sources.list.d/docker.list

apt-get update -q
apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

usermod -aG docker ubuntu
systemctl enable docker
systemctl start docker

mkdir -p /opt/cubcadet
chown ubuntu:ubuntu /opt/cubcadet
