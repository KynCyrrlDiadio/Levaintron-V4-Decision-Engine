# HubBot Installation Guide for Beelink SER5

## Prerequisites
- Fedora Linux (or compatible)
- Python 3.9+ with conda/miniconda
- PostgreSQL with `levaintron_demo` database
- Chrome/Chromium + ChromeDriver

## 1. Install Dependencies

```bash
# Activate your conda environment
conda activate hubbot

# Install Python packages
pip install apscheduler psycopg2-binary selenium
```

## 2. Configure Environment

```bash
# Copy template and edit
cp hubbot.env.template ~/.hubbot.env
chmod 600 ~/.hubbot.env
nano ~/.hubbot.env
```

Fill in your values:
- `DEMO_DATABASE_URL` - PostgreSQL connection string
- `HUB_HASH_TOKEN` - Your Hub authentication hash
- `SMTP_*` - Email settings (Gmail App Password recommended)
- `NOTIFICATION_EMAIL` - Where to send alerts

## 3. Create Log Directory

```bash
sudo mkdir -p /var/log/hubbot
sudo chown demo:demo /var/log/hubbot
```

## 4. Add notified_at Column (one-time)

```sql
ALTER TABLE snapshot_diffs ADD COLUMN IF NOT EXISTS notified_at TIMESTAMP DEFAULT NULL;
```

## 5. Install systemd Service

```bash
# Copy service file
sudo cp hubbot.service /etc/systemd/system/

# Reload systemd
sudo systemctl daemon-reload

# Enable on boot
sudo systemctl enable hubbot

# Start service
sudo systemctl start hubbot

# Check status
sudo systemctl status hubbot
```

## 6. Verify Operation

```bash
# View logs
tail -f /var/log/hubbot/orchestrator.log

# Check scheduled jobs
journalctl -u hubbot -f

# Test notification
python notifier.py --mode pending
```

## Schedule Overview

| Job | Schedule | Description |
|-----|----------|-------------|
| Weekly Baseline | Monday 6:00 AM | Full baseline for all stores |
| Daily Baseline | Tue-Sun 6:00 AM | Daily baseline for all stores |
| Hourly Monitoring | Every hour 6am-10pm | Scrape and detect changes |
| Data Pruning | Daily 3:00 AM | Clean old snapshots |
| Notifications | After each monitor | Email alerts for changes |

## Commands

```bash
# Run immediate monitoring (one-time)
python orchestrator.py --run-now

# Test schedules without running
python orchestrator.py --test

# Preview pending notifications
python notifier.py --mode preview

# Send pending notifications
python notifier.py --mode send

# Show pending changes
python notifier.py --mode pending
```

## Troubleshooting

### Service won't start
```bash
# Check logs
journalctl -u hubbot -e

# Verify environment file
cat ~/.hubbot.env

# Test manually
source ~/.hubbot.env && python orchestrator.py --test
```

### No emails being sent
- Verify SMTP settings in `~/.hubbot.env`
- For Gmail, use App Password (not regular password)
- Check spam folder

### Stores failing
```bash
# Check which stores are failing
python monitoring_service.py --hash "$HUB_HASH_TOKEN" --mode monitor
```
