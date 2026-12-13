#!/usr/bin/env python3
"""
HubBot Orchestrator - Main scheduling daemon for monitoring system
Runs as systemd service on Beelink SER5

Schedules:
- Weekly baseline: Monday 1:00 AM
- Daily baseline: Tuesday-Sunday 1:00 AM  
- Monitoring: Every 4 hours at :20 past (2:20, 6:20, 10:20, 14:20, 18:20, 22:20)
- Notifications: After each monitoring run
- Data pruning: Daily 3:00 AM
"""

import os
import sys
import time
import signal
import logging
import subprocess
from datetime import datetime, date
from pathlib import Path

try:
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger
except ImportError:
    print("ERROR: APScheduler not installed. Run: pip install apscheduler", file=sys.stderr)
    sys.exit(1)

SCRIPT_DIR = Path(__file__).parent.absolute()
LOG_DIR = Path("/var/log/hubbot")
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / "orchestrator.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("orchestrator")

scheduler = BlockingScheduler()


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


def job_weekly_baseline():
    """Weekly baseline - runs Monday 1:00 AM"""
    logger.info("=" * 60)
    logger.info("WEEKLY BASELINE - Starting")
    
    token = get_hash_token()
    if not token:
        return
    
    cmd = [
        sys.executable, 
        str(SCRIPT_DIR / "baseline_service.py"),
        "--hash", token,
        "--mode", "baseline",
        "--baseline-type", "weekly"
    ]
    
    success = run_command(cmd, "Weekly Baseline Generation")
    
    if success:
        logger.info("WEEKLY BASELINE - Completed successfully")
    else:
        logger.error("WEEKLY BASELINE - Failed")


def job_daily_baseline():
    """Daily baseline - runs Tuesday-Sunday 1:00 AM"""
    logger.info("=" * 60)
    logger.info("DAILY BASELINE - Starting")
    
    token = get_hash_token()
    if not token:
        return
    
    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "baseline_service.py"),
        "--hash", token,
        "--mode", "baseline",
        "--baseline-type", "daily"
    ]
    
    success = run_command(cmd, "Daily Baseline Generation")
    
    if success:
        logger.info("DAILY BASELINE - Completed successfully")
    else:
        logger.error("DAILY BASELINE - Failed")


def job_hourly_monitoring():
    """Monitoring - runs every 4 hours at :20 past"""
    logger.info("=" * 60)
    logger.info("HOURLY MONITORING - Starting")
    
    token = get_hash_token()
    if not token:
        return
    
    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "monitoring_service.py"),
        "--hash", token,
        "--mode", "monitor"
    ]
    
    success = run_command(cmd, "Hourly Monitoring Scrape")
    
    if success:
        logger.info("HOURLY MONITORING - Completed, triggering notifications")
        job_send_notifications()
    else:
        logger.error("HOURLY MONITORING - Failed")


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
    """Daily data pruning - runs 3:00 AM"""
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
    """Configure all scheduled jobs"""
    
    scheduler.add_job(
        job_weekly_baseline,
        CronTrigger(day_of_week='mon', hour=1, minute=0),
        id='weekly_baseline',
        name='Weekly Baseline (Monday 1:00 AM)',
        replace_existing=True
    )
    
    scheduler.add_job(
        job_daily_baseline,
        CronTrigger(day_of_week='tue-sun', hour=1, minute=0),
        id='daily_baseline',
        name='Daily Baseline (Tue-Sun 1:00 AM)',
        replace_existing=True
    )
    
    scheduler.add_job(
        job_hourly_monitoring,
        CronTrigger(hour='2,6,10,14,18,22', minute=20),
        id='hourly_monitoring',
        name='Monitoring (Every 4 hours: 2:20, 6:20, 10:20, 14:20, 18:20, 22:20)',
        replace_existing=True
    )
    
    scheduler.add_job(
        job_daily_pruning,
        CronTrigger(hour=3, minute=0),
        id='daily_pruning',
        name='Daily Pruning (3:00 AM)',
        replace_existing=True
    )
    
    logger.info("Scheduled jobs:")
    for job in scheduler.get_jobs():
        logger.info(f"  - {job.name}: {job.trigger}")


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully"""
    logger.info(f"Received signal {signum}, shutting down...")
    scheduler.shutdown(wait=False)
    sys.exit(0)


def main():
    """Main entry point"""
    logger.info("=" * 60)
    logger.info("HubBot Orchestrator Starting")
    logger.info(f"Script directory: {SCRIPT_DIR}")
    logger.info(f"Log directory: {LOG_DIR}")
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
    
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    main()
