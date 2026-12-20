#!/bin/bash
set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$DEPLOY_DIR")"
DASHBOARD_DIR="$PROJECT_ROOT/dashboard"
PIPELINE_DIR="$PROJECT_ROOT"
ENV_DIR="/etc/levaintron"

echo "============================================"
echo "  Levaintron — Fedora Deployment"
echo "============================================"
echo ""
echo "  Project root: $PROJECT_ROOT"
echo "  Dashboard:    $DASHBOARD_DIR"
echo "  Pipeline:     $PIPELINE_DIR"
echo ""

# This script installs SYSTEM units that run as user "demo" from
# /home/demo/Levaintron-V4-Decision-Engine (the levaintron VM layout), with the
# pipeline in LIVE mode. On node88 use deploy/node88/install.sh instead.
if ! id demo >/dev/null 2>&1; then
    echo "ERROR: no 'demo' user on this machine — deploy.sh targets the levaintron VM."
    echo "  On node88 use: deploy/node88/install.sh (user units, dry-run pipeline)."
    exit 1
fi

if [ ! -f "$DASHBOARD_DIR/package.json" ]; then
    echo "ERROR: Dashboard not found at $DASHBOARD_DIR"
    echo "  Expected: $DASHBOARD_DIR/package.json"
    exit 1
fi

echo "[1/6] Building TypeScript dashboard..."
cd "$DASHBOARD_DIR"
npm install
npx tsx script/build.ts
echo "  Build complete."

echo ""
echo "[2/6] Setting up environment config..."
sudo mkdir -p "$ENV_DIR"
if [ ! -f "$ENV_DIR/env" ]; then
    sudo cp "$DEPLOY_DIR/levaintron.env.example" "$ENV_DIR/env"
    sudo chmod 600 "$ENV_DIR/env"
    sudo chown demo:demo "$ENV_DIR/env"
    echo "  Created $ENV_DIR/env — EDIT THIS FILE with your actual values!"
    echo "  Run: sudo nano $ENV_DIR/env"
else
    echo "  $ENV_DIR/env already exists (keeping existing config)."
fi

echo ""
echo "[3/6] Installing dashboard production dependencies..."
cd "$DASHBOARD_DIR"
npm install --production 2>/dev/null || npm install
echo "  Dependencies installed."

echo ""
echo "[4/6] Installing systemd services..."
# Stop and disable old timer if it exists
sudo systemctl stop levaintron-pipeline.timer 2>/dev/null || true
sudo systemctl disable levaintron-pipeline.timer 2>/dev/null || true
# Stop old one-shot service if running
sudo systemctl stop levaintron-pipeline.service 2>/dev/null || true

sudo cp "$DEPLOY_DIR/levaintron-dashboard.service" /etc/systemd/system/
sudo cp "$DEPLOY_DIR/levaintron-pipeline.service" /etc/systemd/system/
# Remove old timer unit file
sudo rm -f /etc/systemd/system/levaintron-pipeline.timer
sudo systemctl daemon-reload
echo "  Systemd units installed (timer removed, pipeline is now a persistent daemon)."

echo ""
echo "[5/6] Enabling services..."
sudo systemctl enable levaintron-dashboard.service
sudo systemctl enable levaintron-pipeline.service
echo "  Dashboard and pipeline daemon enabled."

echo ""
echo "[6/6] Starting services..."
sudo systemctl restart levaintron-dashboard.service
sudo systemctl restart levaintron-pipeline.service
echo "  Services started."

echo ""
echo "============================================"
echo "  DEPLOYMENT COMPLETE"
echo "============================================"
echo ""
echo "  Dashboard:      http://localhost:5000"
echo "  Dashboard logs:  sudo journalctl -u levaintron-dashboard -f"
echo "  Pipeline logs:   sudo journalctl -u levaintron-pipeline -f"
echo ""
echo "  Pipeline daemon runs continuously and triggers at 06:00 daily (Mon-Fri)."
echo "  Status:  sudo systemctl status levaintron-pipeline"
echo ""
echo "  For remote access, run:"
echo "    bash $DEPLOY_DIR/setup-tailscale.sh"
echo "============================================"
