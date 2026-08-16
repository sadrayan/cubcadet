#!/usr/bin/env bash
# Deploy to EC2. Run from the repo root:
#   DEPLOY_HOST=<elastic-ip> KEY=~/.ssh/mykey.pem ./scripts/deploy.sh
set -euo pipefail

HOST=${DEPLOY_HOST:?Set DEPLOY_HOST to the EC2 elastic IP}
KEY=${KEY:?Set KEY to the path of your SSH private key}
REMOTE_DIR=/opt/cubcadet

echo "==> Syncing files to $HOST..."
rsync -az --delete \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='__pycache__' \
  --exclude='data/' \
  --exclude='.env' \
  --exclude='_bmad*' \
  --exclude='tests/' \
  . "ubuntu@${HOST}:${REMOTE_DIR}/"

echo "==> Syncing qdrant_data (vector store)..."
rsync -az qdrant_data/ "ubuntu@${HOST}:${REMOTE_DIR}/qdrant_data/"

echo "==> Copying .env..."
scp -i "$KEY" .env "ubuntu@${HOST}:${REMOTE_DIR}/.env"

echo "==> Building and starting containers..."
ssh -i "$KEY" "ubuntu@${HOST}" bash -c "
  cd ${REMOTE_DIR}
  docker compose pull nginx qdrant mysql
  docker compose build --pull
  docker compose up -d
  docker compose ps
"

echo ""
echo "Done. App available at http://${HOST}"
