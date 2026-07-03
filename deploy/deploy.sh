#!/bin/bash
# Push latest code to the server and restart the service.
# Usage: SERVER=root@<your-server-ip> bash deploy/deploy.sh
#   or set SERVER in your env and just: bash deploy/deploy.sh
set -e

SERVER=${SERVER:-""}
if [ -z "$SERVER" ]; then
    echo "Error: set SERVER=root@<your-server-ip>"
    echo "  e.g. SERVER=root@1.2.3.4 bash deploy/deploy.sh"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
APP_DIR="$PROJECT_DIR/conference-processor"

echo "=== Syncing app files to $SERVER:/opt/cutroom/ ==="
rsync -avz --progress \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='.DS_Store' \
    --exclude='input/*' \
    --exclude='transcripts/*' \
    --exclude='summaries/*' \
    --exclude='clips/*' \
    --exclude='reports/*' \
    --exclude='logs/*' \
    --exclude='clip_approvals.json' \
    "$APP_DIR/" "$SERVER:/opt/cutroom/"

echo "=== Syncing deploy files ==="
rsync -avz "$SCRIPT_DIR/" "$SERVER:/opt/cutroom/deploy/"

echo "=== Installing/updating Python dependencies ==="
ssh "$SERVER" "cd /opt/cutroom && venv/bin/pip install -r requirements.txt -q"

echo "=== Fixing ownership ==="
ssh "$SERVER" "chown -R www-data:www-data /opt/cutroom"

echo "=== Restarting service ==="
ssh "$SERVER" "systemctl restart cutroom && sleep 2 && systemctl status cutroom --no-pager -l"

echo ""
echo "=== Deploy complete ==="
IP=$(ssh "$SERVER" "curl -s ifconfig.me 2>/dev/null || hostname -I | awk '{print \$1}'")
echo "Visit: http://$IP"
