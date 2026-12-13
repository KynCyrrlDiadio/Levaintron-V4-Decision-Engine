#!/usr/bin/env python3
"""
Groq Rate Limiter & Usage Tracker
Prevents hitting Groq's 30 RPM limit and tracks API usage
"""

import time
import json
import os
from datetime import datetime
from collections import deque
from typing import Optional


class RateLimiter:
    """Simple rate limiter for Groq API (30 RPM)"""
    
    def __init__(self, requests_per_minute: int = 30):
        """
        Initialize rate limiter
        
        Args:
            requests_per_minute: Maximum requests allowed per minute (default: 30 for Groq free tier)
        """
        self.rpm = requests_per_minute
        self.request_times = deque(maxlen=requests_per_minute)
        self.window_seconds = 60.0
    
    def wait_if_needed(self):
        """Wait if we're about to exceed rate limit"""
        now = time.time()
        
        # Remove requests older than 60 seconds
        while self.request_times and (now - self.request_times[0] >= self.window_seconds):
            self.request_times.popleft()
        
        # If we're at the limit, wait
        if len(self.request_times) >= self.rpm:
            sleep_time = self.window_seconds - (now - self.request_times[0]) + 0.1  # +0.1s buffer
            if sleep_time > 0:
                print(f"⏸️  Rate limit protection: waiting {sleep_time:.1f}s...")
                time.sleep(sleep_time)
        
        # Record this request
        self.request_times.append(time.time())
    
    def get_current_rpm(self) -> int:
        """Get current requests in the last minute"""
        now = time.time()
        # Count requests in last 60 seconds
        recent = [t for t in self.request_times if (now - t) < self.window_seconds]
        return len(recent)


class UsageTracker:
    """Track Groq API usage (calls, tokens, estimated cost)"""
    
    def __init__(self, log_file: str = "qwen_manager/groq_usage.json"):
        """
        Initialize usage tracker
        
        Args:
            log_file: Path to usage log file
        """
        self.log_file = log_file
        self.session_stats = {
            'total_requests': 0,
            'total_tokens_input': 0,
            'total_tokens_output': 0,
            'total_tokens': 0,
            'session_start': datetime.now().isoformat()
        }
        self.daily_stats = self._load_daily_stats()
    
    def _load_daily_stats(self) -> dict:
        """Load today's usage stats from file"""
        today = datetime.now().strftime('%Y-%m-%d')
        
        if os.path.exists(self.log_file):
            try:
                with open(self.log_file, 'r') as f:
                    all_stats = json.load(f)
                    return all_stats.get(today, {
                        'date': today,
                        'total_requests': 0,
                        'total_tokens': 0,
                        'sessions': []
                    })
            except:
                pass
        
        return {
            'date': today,
            'total_requests': 0,
            'total_tokens': 0,
            'sessions': []
        }
    
    def _save_daily_stats(self):
        """Save daily stats to file"""
        today = datetime.now().strftime('%Y-%m-%d')
        
        # Load all historical data
        all_stats = {}
        if os.path.exists(self.log_file):
            try:
                with open(self.log_file, 'r') as f:
                    all_stats = json.load(f)
            except:
                pass
        
        # Update today's data
        all_stats[today] = self.daily_stats
        
        # Save back to file
        with open(self.log_file, 'w') as f:
            json.dump(all_stats, f, indent=2)
    
    def record_request(self, input_tokens: int = 0, output_tokens: int = 0):
        """
        Record an API request
        
        Args:
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
        """
        # Update session stats
        self.session_stats['total_requests'] += 1
        self.session_stats['total_tokens_input'] += input_tokens
        self.session_stats['total_tokens_output'] += output_tokens
        self.session_stats['total_tokens'] += (input_tokens + output_tokens)
        
        # Update daily stats
        self.daily_stats['total_requests'] += 1
        self.daily_stats['total_tokens'] += (input_tokens + output_tokens)
    
    def end_session(self, session_id: Optional[str] = None):
        """Save session stats at end of session"""
        self.session_stats['session_end'] = datetime.now().isoformat()
        self.session_stats['session_id'] = session_id
        
        # Add to daily sessions
        self.daily_stats['sessions'].append(self.session_stats.copy())
        
        # Save to file
        self._save_daily_stats()
    
    def get_session_summary(self) -> str:
        """Get human-readable session summary"""
        return (
            f"📊 Session Usage:\n"
            f"   • Requests: {self.session_stats['total_requests']}\n"
            f"   • Tokens: {self.session_stats['total_tokens']:,} "
            f"({self.session_stats['total_tokens_input']:,} in, {self.session_stats['total_tokens_output']:,} out)"
        )
    
    def get_daily_summary(self) -> str:
        """Get human-readable daily summary"""
        today = datetime.now().strftime('%Y-%m-%d')
        rpm_percent = (self.daily_stats['total_requests'] / 1000) * 100  # 1K RPD limit
        tpm_percent = (self.daily_stats['total_tokens'] / 200000) * 100  # 200K TPD limit
        
        return (
            f"📈 Daily Usage ({today}):\n"
            f"   • Requests: {self.daily_stats['total_requests']}/1,000 ({rpm_percent:.1f}% of limit)\n"
            f"   • Tokens: {self.daily_stats['total_tokens']:,}/200,000 ({tpm_percent:.1f}% of limit)\n"
            f"   • Sessions: {len(self.daily_stats['sessions'])}"
        )
    
    def get_current_rpm(self) -> int:
        """Get requests in current session"""
        return self.session_stats['total_requests']
