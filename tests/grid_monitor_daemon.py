#!/usr/bin/env python3
"""
Levaintron Grid Monitor Daemon

Bridges the MLP pipeline with the Baseline_HubBot multi-store scraper.
Watches for MLP pipeline completion, then triggers full HUB hub baseline
and monitoring scrapes across all Route 7001 stores.

Flow:
  1. MLP pipeline completes → drops marker file
  2. This daemon detects marker → runs baseline_service.py (all stores)
  3. Every MONITOR_INTERVAL hours → runs monitoring_service.py (diff check)
  4. On next MLP completion → new baseline (resets monitoring cycle)

The Baseline_HubBot scripts handle their own Chrome sessions, DB writes,
and store iteration. This daemon only orchestrates timing.

Usage:
    python3 -m tests.grid_monitor_daemon
    python3 -m tests.grid_monitor_daemon --run-now              # immediate baseline
    python3 -m tests.grid_monitor_daemon --monitor-interval 4
    python3 -m tests.grid_monitor_daemon --once baseline        # one-shot baseline
    python3 -m tests.grid_monitor_daemon --once monitor         # one-shot monitor

Environment:
    MONITOR_INTERVAL_HOURS=4          (default: 4)
    GRID_MONITOR_MARKER=/tmp/levaintron_pipeline_complete
    HUB_HASH_TOKEN=...               (required by Baseline_HubBot scripts)
    DEMO_DATABASE_URL=...                  (required by Baseline_HubBot scripts)
"""

import sys
import os
import subprocess
import time
import signal
import argparse
import logging
import threading
from datetime import datetime
from pathlib import Path

sys.path.insert(0, '.')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('grid-monitor')

shutdown_event = threading.Event()

# Pipeline completion marker — MLP daemon writes this after a successful run
DEFAULT_MARKER_PATH = '/tmp/levaintron_pipeline_complete'

# Path to Baseline_HubBot scraper scripts
HUBBOT_DIR = Path(__file__).resolve().parent.parent / 'Baseline_HubBot' / 'Application_env' / 'server' / 'python-scraper'


def signal_handler(signum, frame):
    sig_name = signal.Signals(signum).name
    logger.info(f"Received {sig_name} — shutting down gracefully...")
    shutdown_event.set()


signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGINT, signal_handler)


def load_hubbot_env():
    """Load all variables from hubbot.env into os.environ (fallback for vars not set by systemd)."""
    env_file = HUBBOT_DIR / 'hubbot.env'
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            continue
        key, val = line.split('=', 1)
        val = val.strip()
        # Strip surrounding quotes (systemd style)
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        # Only set if not already in environment (don't override systemd-provided values)
        if key not in os.environ:
            os.environ[key] = val


def get_hash_token():
    """Get HUB_HASH_TOKEN from environment or hash file."""
    token = os.environ.get('HUB_HASH_TOKEN')
    if token:
        return token
    # Fallback: load full hubbot.env
    load_hubbot_env()
    return os.environ.get('HUB_HASH_TOKEN')


def check_pipeline_marker(marker_path):
    """Check if MLP pipeline has signalled completion since our last baseline."""
    p = Path(marker_path)
    if not p.exists():
        return None
    try:
        return p.read_text().strip()
    except Exception:
        return None


def consume_pipeline_marker(marker_path):
    """Remove marker after we've captured the baseline."""
    try:
        Path(marker_path).unlink(missing_ok=True)
    except Exception as e:
        logger.warning(f"Could not remove marker: {e}")


def run_hubbot_command(cmd, description):
    """
    Run a Baseline_HubBot script via subprocess with real-time log streaming.
    Same pattern as baseline_orchestrator.py's run_command().
    """
    logger.info(f"Starting: {description}")
    start_time = time.time()

    try:
        process = subprocess.Popen(
            cmd,
            cwd=str(HUBBOT_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        for line in process.stdout:
            line = line.rstrip('\n')
            if line:
                logger.info(f"  | {line}")

        process.wait(timeout=3600)
        elapsed = time.time() - start_time

        if process.returncode == 0:
            logger.info(f"Completed: {description} ({elapsed:.1f}s)")
            return True
        else:
            logger.error(f"Failed: {description} (exit code {process.returncode}, {elapsed:.1f}s)")
            return False

    except subprocess.TimeoutExpired:
        process.kill()
        logger.error(f"Timeout: {description} exceeded 1 hour")
        return False
    except Exception as e:
        logger.error(f"Error running {description}: {e}")
        return False


def run_baseline(hash_token, baseline_type='daily'):
    """Run Baseline_HubBot baseline capture for all stores."""
    logger.info(f"{'='*60}")
    logger.info(f"BASELINE SCRAPE — type={baseline_type}, all stores")
    logger.info(f"{'='*60}")

    cmd = [
        sys.executable,
        str(HUBBOT_DIR / 'baseline_service.py'),
        '--hash', hash_token,
        '--mode', 'baseline',
        '--baseline-type', baseline_type,
    ]

    return run_hubbot_command(cmd, f"Baseline ({baseline_type})")


def run_monitor(hash_token):
    """Run Baseline_HubBot monitoring scrape (diff against active baseline)."""
    logger.info(f"{'='*60}")
    logger.info(f"MONITORING SCRAPE — all stores")
    logger.info(f"{'='*60}")

    cmd = [
        sys.executable,
        str(HUBBOT_DIR / 'monitoring_service.py'),
        '--hash', hash_token,
        '--mode', 'monitor',
    ]

    success = run_hubbot_command(cmd, "Monitoring Scrape")

    # Send notifications if monitoring found changes
    if success:
        notifier_script = HUBBOT_DIR / 'notifier.py'
        if notifier_script.exists():
            cmd_notify = [
                sys.executable,
                str(notifier_script),
                '--mode', 'send',
            ]
            run_hubbot_command(cmd_notify, "Send Notifications")

    return success


def main():
    parser = argparse.ArgumentParser(description='Levaintron Grid Monitor Daemon')
    parser.add_argument('--monitor-interval', type=float,
                        default=float(os.environ.get('MONITOR_INTERVAL_HOURS', '4')),
                        help='Hours between monitoring scrapes (default: 4)')
    parser.add_argument('--marker-path',
                        default=os.environ.get('GRID_MONITOR_MARKER', DEFAULT_MARKER_PATH),
                        help='Path to pipeline completion marker file')
    parser.add_argument('--run-now', action='store_true',
                        help='Capture baseline immediately on startup')
    parser.add_argument('--once', choices=['baseline', 'monitor'],
                        help='Run a single scrape and exit (no daemon loop)')

    args = parser.parse_args()

    # Load hubbot.env so SMTP vars are available for notifier subprocess
    load_hubbot_env()

    # Validate environment
    hash_token = get_hash_token()
    if not hash_token:
        logger.error("No HUB_HASH_TOKEN found in environment or hubbot.env")
        sys.exit(1)

    if not HUBBOT_DIR.exists():
        logger.error(f"Baseline_HubBot scripts not found at {HUBBOT_DIR}")
        sys.exit(1)

    # Ensure DEMO_DATABASE_URL is set for HubBot subprocess scripts
    if not os.environ.get('DEMO_DATABASE_URL'):
        os.environ['DEMO_DATABASE_URL'] = 'postgresql://postgres:CHANGE_ME@127.0.0.1:5432/levaintron_demo'

    # Also export HUB_HASH_TOKEN so subprocess inherits it
    os.environ['HUB_HASH_TOKEN'] = hash_token

    # One-shot mode: run once and exit
    if args.once:
        if args.once == 'baseline':
            success = run_baseline(hash_token)
        else:
            success = run_monitor(hash_token)
        sys.exit(0 if success else 1)

    # Daemon mode
    logger.info(f"{'='*60}")
    logger.info(f"Levaintron Grid Monitor Daemon Starting")
    logger.info(f"  Monitor interval: {args.monitor_interval}h")
    logger.info(f"  Marker path: {args.marker_path}")
    logger.info(f"  HubBot scripts: {HUBBOT_DIR}")
    logger.info(f"  PID: {os.getpid()}")
    logger.info(f"{'='*60}")

    last_baseline_time = None
    last_monitor_time = None

    if args.run_now:
        logger.info("--run-now: capturing immediate baseline...")
        if run_baseline(hash_token):
            last_baseline_time = datetime.now()
            logger.info(f"Baseline captured at {last_baseline_time.strftime('%H:%M:%S')}")
        else:
            logger.error("Initial baseline failed — will retry on next marker or interval")

    while not shutdown_event.is_set():
        # Check for pipeline completion marker
        marker = check_pipeline_marker(args.marker_path)
        if marker:
            logger.info(f"Pipeline completion detected: {marker}")
            # Wait for HUB to settle after MLP submit
            time.sleep(30)

            if run_baseline(hash_token, baseline_type='daily'):
                last_baseline_time = datetime.now()
                last_monitor_time = None  # reset monitor cycle
                consume_pipeline_marker(args.marker_path)
                logger.info(f"Post-pipeline baseline captured — next monitor in {args.monitor_interval}h")
            else:
                logger.error("Post-pipeline baseline failed — marker preserved for retry")

        # Check if it's time for a monitoring scrape
        elif last_baseline_time:
            since_last = datetime.now() - (last_monitor_time or last_baseline_time)
            interval_secs = args.monitor_interval * 3600

            if since_last.total_seconds() >= interval_secs:
                logger.info(f"Monitor interval reached ({args.monitor_interval}h since last scrape)")
                run_monitor(hash_token)
                last_monitor_time = datetime.now()

        # Sleep 60s between checks
        if shutdown_event.wait(timeout=60):
            break

    logger.info("Grid Monitor daemon shutdown complete.")


if __name__ == '__main__':
    main()
