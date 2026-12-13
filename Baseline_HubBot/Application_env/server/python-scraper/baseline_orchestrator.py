#!/usr/bin/env python3
"""
HubBot Orchestrator - Main scheduling daemon for monitoring system
Runs as systemd service on Beelink SER5

Synchronized with Levaintron MLP pipeline via marker file:
- Pipeline daemon writes /tmp/levaintron_pipeline_complete on success
- HubBot watches for this marker, runs baseline when detected, deletes it
- No fixed baseline time — always runs AFTER pipeline finishes

Schedules:
- Baseline: Triggered by pipeline completion marker (not cron)
- Marker watch: Every 60 seconds between 3:00-5:00 AM
- Monitoring: Every 6 hours (0:25, 6:25, 12:25, 18:25)
- Notifications: After each monitoring run
- Data pruning: Daily 5:00 AM
"""

import os
import sys
import time
import signal
import logging
import subprocess
import threading
from datetime import datetime, date
from pathlib import Path

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
except ImportError:
    print("ERROR: APScheduler not installed. Run: pip install apscheduler", file=sys.stderr)
    sys.exit(1)

SCRIPT_DIR = Path(__file__).parent.absolute()
LOG_DIR = Path("/var/log/hubbot")
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Marker file written by Levaintron pipeline daemon on successful completion
PIPELINE_MARKER_PATH = os.environ.get(
    'PIPELINE_MARKER_PATH',
    '/tmp/levaintron_pipeline_complete'
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / "orchestrator.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("orchestrator")

scheduler = BackgroundScheduler()
shutdown_event = threading.Event()

# Track today's baseline to avoid duplicate runs
_baseline_run_date = None


def get_hash_token():
    """Get HUB_HASH_TOKEN from environment"""
    token = os.environ.get('HUB_HASH_TOKEN')
    if not token:
        logger.error("HUB_HASH_TOKEN not set in environment")
        return None
    return token


def run_command(cmd, description):
    """Run a command and stream output to log in real-time"""
    logger.info(f"Starting: {description}")
    start_time = time.time()

    try:
        process = subprocess.Popen(
            cmd,
            cwd=str(SCRIPT_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        stdout_lines = []
        for line in process.stdout:
            line = line.rstrip('\n')
            if line:
                logger.info(f"  | {line}")
                stdout_lines.append(line)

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
        logger.error(f"Error: {description} - {e}")
        return False


def job_pipeline_triggered_baseline():
    """
    Check for pipeline completion marker and run baseline if found.
    Called every 60 seconds by the scheduler. Only acts when
    the marker file exists (written by Levaintron pipeline daemon).
    """
    global _baseline_run_date

    marker = Path(PIPELINE_MARKER_PATH)
    if not marker.exists():
        return

    today = date.today()
    if _baseline_run_date == today:
        # Already ran baseline today — delete stale marker and skip
        try:
            marker.unlink()
        except OSError:
            pass
        return

    # Read the run ID from the marker
    try:
        run_id = marker.read_text().strip()
    except Exception:
        run_id = "unknown"

    logger.info("=" * 60)
    logger.info(f"PIPELINE MARKER DETECTED — run_id={run_id}")
    logger.info(f"Triggering post-pipeline baseline...")
    logger.info("=" * 60)

    # Delete marker BEFORE running baseline to prevent re-trigger
    try:
        marker.unlink()
        logger.info(f"Marker file consumed: {PIPELINE_MARKER_PATH}")
    except OSError as e:
        logger.warning(f"Could not delete marker: {e}")

    # Determine baseline type
    is_monday = today.weekday() == 0
    baseline_type = "weekly" if is_monday else "daily"

    token = get_hash_token()
    if not token:
        return

    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "baseline_service.py"),
        "--hash", token,
        "--mode", "baseline",
        "--baseline-type", baseline_type
    ]

    success = run_command(cmd, f"Post-Pipeline {baseline_type.title()} Baseline")

    if success:
        _baseline_run_date = today
        logger.info(f"POST-PIPELINE BASELINE ({baseline_type}) — Completed successfully")
    else:
        logger.error(f"POST-PIPELINE BASELINE ({baseline_type}) — Failed")


def job_hourly_monitoring():
    """Monitoring — runs every 6 hours, compares to latest baseline"""
    logger.info("=" * 60)
    logger.info("MONITORING - Starting")

    token = get_hash_token()
    if not token:
        return

    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "monitoring_service.py"),
        "--hash", token,
        "--mode", "monitor"
    ]

    success = run_command(cmd, "Monitoring Scrape")

    if success:
        logger.info("MONITORING - Completed, triggering notifications")
        job_send_notifications()
    else:
        logger.error("MONITORING - Failed")


def job_send_notifications():
    """Send email notifications for detected changes"""
    logger.info("NOTIFICATIONS - Checking for changes")

    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "notifier.py"),
        "--mode", "send"
    ]

    success = run_command(cmd, "Email Notifications")

    if success:
        logger.info("NOTIFICATIONS - Completed")
    else:
        logger.warning("NOTIFICATIONS - No changes or send failed")


def job_daily_pruning():
    """Daily data pruning"""
    logger.info("=" * 60)
    logger.info("DATA PRUNING - Starting")

    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "pruner.py")
    ]

    success = run_command(cmd, "Data Pruning")

    if success:
        logger.info("DATA PRUNING - Completed")
    else:
        logger.error("DATA PRUNING - Failed")


def setup_schedules():
    """Configure all scheduled jobs — baseline triggered by pipeline, not cron"""

    # Watch for pipeline completion marker every 60 seconds
    # The marker file is only written by the MLP pipeline daemon after
    # a successful run, so this is effectively event-driven via polling
    scheduler.add_job(
        job_pipeline_triggered_baseline,
        IntervalTrigger(seconds=60),
        id='pipeline_marker_watch',
        name='Pipeline Marker Watch (every 60s)',
        replace_existing=True
    )

    # Monitoring every 6 hours — catches external changes around the clock
    scheduler.add_job(
        job_hourly_monitoring,
        CronTrigger(hour='*/6', minute=25),
        id='hourly_monitoring',
        name='Monitoring (Every 6 hours: 0:25, 6:25, 12:25, 18:25)',
        replace_existing=True
    )

    # Pruning at 5:00 AM — after both pipeline and baseline are long done
    scheduler.add_job(
        job_daily_pruning,
        CronTrigger(hour=5, minute=0),
        id='daily_pruning',
        name='Daily Pruning (5:00 AM)',
        replace_existing=True
    )

    logger.info("Scheduled jobs:")
    for job in scheduler.get_jobs():
        logger.info(f"  - {job.name}: {job.trigger}")


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully"""
    logger.info(f"Received signal {signum}, shutting down...")
    shutdown_event.set()
    scheduler.shutdown(wait=False)


def main():
    """Main entry point"""
    logger.info("=" * 60)
    logger.info("HubBot Orchestrator Starting")
    logger.info(f"Script directory: {SCRIPT_DIR}")
    logger.info(f"Log directory: {LOG_DIR}")
    logger.info(f"Pipeline marker: {PIPELINE_MARKER_PATH}")
    logger.info("=" * 60)

    if not get_hash_token():
        logger.error("Cannot start without HUB_HASH_TOKEN")
        sys.exit(1)

    if not os.environ.get('DEMO_DATABASE_URL'):
        logger.error("Cannot start without DEMO_DATABASE_URL")
        sys.exit(1)

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    setup_schedules()

    if len(sys.argv) > 1:
        if sys.argv[1] == '--run-now':
            logger.info("Running immediate monitoring...")
            job_hourly_monitoring()
            return
        elif sys.argv[1] == '--test':
            logger.info("Test mode - showing schedule and exiting")
            return

    logger.info("Starting scheduler...")
    logger.info(f"Baseline will trigger when pipeline writes: {PIPELINE_MARKER_PATH}")

    scheduler.start()

    # Keep main thread alive (BackgroundScheduler runs in background thread)
    try:
        while not shutdown_event.is_set():
            shutdown_event.wait(timeout=10)
    except (KeyboardInterrupt, SystemExit):
        pass

    logger.info("Scheduler stopped")


if __name__ == "__main__":
    main()
