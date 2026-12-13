# Levaintron Deployment — Fedora Compute Cluster

## Quick Start

```bash
# 1. Deploy the dashboard + systemd services
bash deploy/deploy.sh

# 2. Edit your environment config
sudo nano /etc/levaintron/env

# 3. Set up remote access (Tailscale)
bash deploy/setup-tailscale.sh

# 4. Install Tailscale on your phone and log in
#    Then access: http://<tailscale-ip>:5000
```

## Architecture

```
Phone (anywhere) → Tailscale VPN → Fedora Server:5000
                                         │
                    ┌────────────────────┤
                    │                    │
              Dashboard (Express)   Pipeline (Python)
              React UI + API        MLP + Selenium
                    │                    │
                    └──── PostgreSQL ────┘
```

## Services

| Service | Type | Purpose |
|---------|------|---------|
| `levaintron-dashboard` | Long-running | Express server on port 5000 |
| `levaintron-pipeline` | Long-running (daemon) | Persistent process with internal 6 AM Mon-Fri scheduler |

## Commands

```bash
# Dashboard
sudo systemctl status levaintron-dashboard
sudo systemctl restart levaintron-dashboard
sudo journalctl -u levaintron-dashboard -f

# Pipeline daemon
sudo systemctl status levaintron-pipeline
sudo systemctl restart levaintron-pipeline
sudo journalctl -u levaintron-pipeline -f
```

## Remote Access

Tailscale creates a secure mesh VPN between your devices. No port forwarding needed.

1. Server: `bash deploy/setup-tailscale.sh`
2. Phone: Install Tailscale app, log in with same account
3. Access: `http://<tailscale-ip>:5000/control`

## Files

```
deploy/
├── deploy.sh                    # Main deployment script
├── setup-tailscale.sh           # Tailscale installation
├── levaintron-dashboard.service  # Dashboard systemd unit
├── levaintron-pipeline.service   # Pipeline daemon unit (internal scheduler)
├── levaintron.env.example        # Environment template
├── migrate_products_schema.sql  # DB migration for product columns
└── README.md                    # This file
```
