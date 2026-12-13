#!/usr/bin/env python3
"""
Session Manager for Qwen Manager
Handles conversation memory and context persistence
"""

import sqlite3
import json
import os
from datetime import datetime
from typing import List, Dict, Optional

class SessionManager:
    """Manages conversation sessions and memory"""

    def __init__(self, db_path=None):
        # Default to placing database in the same directory as this module
        if db_path is None:
            module_dir = os.path.dirname(os.path.abspath(__file__))
            db_path = os.path.join(module_dir, 'qwen_sessions.db')
        self.db_path = db_path
        self._init_database()
    
    def _init_database(self):
        """Initialize session database"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        # Sessions table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                summary TEXT
            )
        ''')
        
        # Messages table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id)
            )
        ''')
        
        # Tool calls table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tool_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                tool_name TEXT NOT NULL,
                parameters TEXT,
                result TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id)
            )
        ''')
        
        conn.commit()
        conn.close()
    
    def create_session(self, session_id: str) -> bool:
        """Create a new session"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        try:
            cursor.execute('''
                INSERT INTO sessions (session_id)
                VALUES (?)
            ''', (session_id,))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False
        finally:
            conn.close()
    
    def add_message(self, session_id: str, role: str, content: str, metadata: Optional[Dict] = None):
        """Add a message to the session"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        # Update session last_active
        cursor.execute('''
            UPDATE sessions 
            SET last_active = CURRENT_TIMESTAMP 
            WHERE session_id = ?
        ''', (session_id,))
        
        # Add message
        cursor.execute('''
            INSERT INTO messages (session_id, role, content, metadata)
            VALUES (?, ?, ?, ?)
        ''', (session_id, role, content, json.dumps(metadata) if metadata else None))
        
        conn.commit()
        conn.close()
    
    def add_tool_call(self, session_id: str, tool_name: str, parameters: Dict, result: any):
        """Record a tool call"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO tool_calls (session_id, tool_name, parameters, result)
            VALUES (?, ?, ?, ?)
        ''', (session_id, tool_name, json.dumps(parameters), json.dumps(result)))
        
        conn.commit()
        conn.close()
    
    def get_conversation_history(self, session_id: str, limit: int = 20) -> List[Dict]:
        """Get recent conversation history"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT role, content, timestamp
            FROM messages
            WHERE session_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        ''', (session_id, limit))
        
        messages = [
            {'role': row[0], 'content': row[1], 'timestamp': row[2]}
            for row in reversed(cursor.fetchall())
        ]
        
        conn.close()
        return messages
    
    def get_recent_tool_calls(self, session_id: str, limit: int = 10) -> List[Dict]:
        """Get recent tool executions"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT tool_name, parameters, result, timestamp
            FROM tool_calls
            WHERE session_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        ''', (session_id, limit))
        
        tool_calls = [
            {
                'tool': row[0],
                'params': json.loads(row[1]),
                'result': json.loads(row[2]),
                'timestamp': row[3]
            }
            for row in reversed(cursor.fetchall())
        ]
        
        conn.close()
        return tool_calls
    
    def update_session_summary(self, session_id: str, summary: str):
        """Update session summary for context compression"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE sessions 
            SET summary = ? 
            WHERE session_id = ?
        ''', (summary, session_id))
        
        conn.commit()
        conn.close()
    
    def get_session_summary(self, session_id: str) -> Optional[str]:
        """Get session summary"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        cursor.execute('SELECT summary FROM sessions WHERE session_id = ?', (session_id,))
        result = cursor.fetchone()
        
        conn.close()
        return result[0] if result else None
    
    def list_sessions(self) -> List[Dict]:
        """List all sessions"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT session_id, created_at, last_active
            FROM sessions
            ORDER BY last_active DESC
        ''')
        
        sessions = [
            {'id': row[0], 'created': row[1], 'last_active': row[2]}
            for row in cursor.fetchall()
        ]
        
        conn.close()
        return sessions

    def clear_session(self, session_id: str) -> bool:
        """Clear all messages and tool calls for a session (stronger isolation)"""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        cursor = conn.cursor()

        try:
            cursor.execute('DELETE FROM messages WHERE session_id = ?', (session_id,))
            deleted_messages = cursor.rowcount
            cursor.execute('DELETE FROM tool_calls WHERE session_id = ?', (session_id,))
            deleted_tools = cursor.rowcount
            cursor.execute('UPDATE sessions SET summary = NULL WHERE session_id = ?', (session_id,))
            conn.commit()
            print(f"🧹 Cleared session {session_id}: {deleted_messages} messages, {deleted_tools} tool calls")
            return True
        except Exception as e:
            print(f"⚠️  Error clearing session: {e}")
            return False
        finally:
            conn.close()

