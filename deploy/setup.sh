#!/bin/bash
# Run as root on a fresh Ubuntu 22.04 VPS.
# Usage: bash setup.sh
set -e

echo "=== [1/7] Updating packages ==="
apt-get update -qq && apt-get upgrade -y -qq

echo "=== [2/7] Installing system dependencies ==="
apt-get install -y -qq \
    python3 python3-pip python3-venv \
    ffmpeg \
    nginx \
    certbot python3-certbot-nginx \
    git curl wget htop

echo "=== [3/7] Creating app directory ==="
mkdir -p /opt/cutroom/{input,transcripts,summaries,clips,reports,logs}
chown -R www-data:www-data /opt/cutroom

echo "=== [4/7] Configuring nginx ==="
cp /opt/cutroom/deploy/nginx.conf /etc/nginx/sites-available/cutroom
ln -sf /etc/nginx/sites-available/cutroom /etc/nginx/sites-enabled/cutroom
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

echo "=== [5/7] Installing systemd service ==="
cp /opt/cutroom/deploy/cutroom.service /etc/systemd/system/cutroom.service
systemctl daemon-reload
systemctl enable cutroom

echo "=== [6/7] Setting up Python virtualenv ==="
cd /opt/cutroom
python3 -m venv venv
venv/bin/pip install --upgrade pip -q
venv/bin/pip install -r requirements.txt -q

echo "=== [7/7] Configuring firewall ==="
ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable

echo ""
echo "============================================="
echo "Setup complete!"
echo ""
echo "REQUIRED: Edit /opt/cutroom/config.json and set:"
echo "  - anthropic_api_key"
echo "  - auth_password"
echo ""
echo "Then run:  systemctl start cutroom"
echo "Check:     systemctl status cutroom"
echo "Visit:     http://$(curl -s ifconfig.me)"
echo ""
echo "For HTTPS (after pointing your domain here):"
echo "  certbot --nginx -d yourdomain.com"
echo "============================================="
