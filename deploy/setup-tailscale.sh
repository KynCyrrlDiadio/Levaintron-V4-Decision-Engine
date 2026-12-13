#!/bin/bash
set -euo pipefail

echo "============================================"
echo "  Levaintron — Tailscale Remote Access Setup"
echo "  Fedora Server Configuration"
echo "============================================"
echo ""

if ! command -v tailscale &> /dev/null; then
    echo "[1/4] Installing Tailscale..."
    sudo dnf install -y dnf-plugins-core
    sudo dnf config-manager --add-repo https://pkgs.tailscale.com/stable/fedora/tailscale.repo
    sudo dnf install -y tailscale
    echo "  Tailscale installed."
else
    echo "[1/4] Tailscale already installed."
fi

echo ""
echo "[2/4] Enabling and starting Tailscale daemon..."
sudo systemctl enable --now tailscaled
echo "  tailscaled is running."

echo ""
echo "[3/4] Authenticating with Tailscale..."
echo "  A browser window will open (or a URL will be displayed)."
echo "  Log in with your Tailscale account to connect this machine."
echo ""
sudo tailscale up

echo ""
echo "[4/4] Configuring firewall for Levaintron dashboard..."
TAILSCALE_IF=$(tailscale status --json | python3 -c "import sys,json; print(json.load(sys.stdin).get('Self',{}).get('TailscaleIPs',[''])[0])" 2>/dev/null || echo "")

if command -v firewall-cmd &> /dev/null; then
    sudo firewall-cmd --zone=trusted --add-interface=tailscale0 --permanent 2>/dev/null || true
    sudo firewall-cmd --zone=trusted --add-port=5000/tcp --permanent 2>/dev/null || true
    sudo firewall-cmd --reload 2>/dev/null || true
    echo "  Firewall configured: port 5000 open on Tailscale interface."
else
    echo "  No firewall-cmd found. If using iptables, allow port 5000 on tailscale0."
fi

echo ""
echo "============================================"
echo "  SETUP COMPLETE"
echo "============================================"
TAILSCALE_IP=$(tailscale ip -4 2>/dev/null || echo "unknown")
echo ""
echo "  Your Tailscale IP: ${TAILSCALE_IP}"
echo ""
echo "  NEXT STEPS:"
echo "  1. Install Tailscale on your phone (iOS/Android)"
echo "  2. Log in with the same Tailscale account"
echo "  3. Access Levaintron dashboard at:"
echo ""
echo "     http://${TAILSCALE_IP}:5000"
echo ""
echo "  This URL works from anywhere in the world"
echo "  as long as both devices are on your Tailscale network."
echo "============================================"
