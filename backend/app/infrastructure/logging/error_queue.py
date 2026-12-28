from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any
import uuid
from datetime import datetime

from backend.app.infrastructure.logging.logger import get_logger

logger = get_logger(__name__)

# Maximum queue size (to prevent unbounded memory usage)
MAX_QUEUE_SIZE = 1000


@dataclass
class ErrorLogPayload:
    """Serializable representation of an error log for queuing."""

    id: str  # UUID string
    trace_id: str  # UUID string
    timestamp: str  # ISO format datetime
    status_code: int
    error_code: str
    error_type: str
    error_message: str
    file_name: Optional[str]
    line_number: Optional[int]
    stack_trace: Optional[str]
    path: str
    method: str
    request_body: Optional[str]
    request_body_truncated: bool
    query_params: Optional[Dict[str, Any]]
    headers: Optional[Dict[str, Any]]
    tenant_id: Optional[str]  # UUID string
    user_id: Optional[str]  # UUID string
    ip_address: Optional[str]
    correlation_id: Optional[str]


class ErrorLogQueue:
    """
    In-memory FIFO queue for error logs.
    
    Used for fallback persistence when database write fails.
    Allows graceful degradation: errors are queued locally
    and replayed when database becomes available.
    
    Thread-safe queue (uses asyncio.Queue or deque with lock).
    Bounded to MAX_QUEUE_SIZE to prevent memory bloat.
    
    Typically used by ErrorLogger when repository.save_error() fails.
    Drained by background worker in ErrorLogQueueWorker (Phase 2).
    """

    def __init__(self):
        """Initialize empty queue."""
        self._queue: deque = deque(maxlen=MAX_QUEUE_SIZE)
        self._lock = asyncio.Lock()
        self._stats = {"enqueued": 0, "discarded": 0, "current_size": 0}

    async def enqueue(self, payload: ErrorLogPayload) -> bool:
        """
        Add error log to queue.
        
        Args:
            payload: ErrorLogPayload instance
            
        Returns:
            True if enqueued, False if queue was full
        """
        try:
            async with self._lock:
                if len(self._queue) >= MAX_QUEUE_SIZE:
                    self._stats["discarded"] += 1
                    logger.warning(
                        "Error log queue full, dropping oldest entry",
                        extra={
                            "queue_size": len(self._queue),
                            "max_size": MAX_QUEUE_SIZE,
                        },
                    )
                
                self._queue.append(asdict(payload))
                self._stats["enqueued"] += 1
                self._stats["current_size"] = len(self._queue)
                return True
        except Exception as exc:
            logger.error("Failed to enqueue error log", extra={"error": str(exc)})
            return False

    async def dequeue_batch(self, batch_size: int = 10) -> List[Dict[str, Any]]:
        """
        Retrieve up to batch_size error logs from queue (FIFO).
        
        Args:
            batch_size: Maximum number of items to pop
            
        Returns:
            List of error log payloads (dicts)
        """
        try:
            async with self._lock:
                batch = []
                for _ in range(min(batch_size, len(self._queue))):
                    batch.append(self._queue.popleft())
                self._stats["current_size"] = len(self._queue)
                return batch
        except Exception as exc:
            logger.error("Failed to dequeue error log batch", extra={"error": str(exc)})
            return []

    async def size(self) -> int:
        """Return current queue size."""
        async with self._lock:
            return len(self._queue)

    def get_stats(self) -> Dict[str, Any]:
        """
        Return queue statistics.
        
        Returns:
            Dict with keys: enqueued, discarded, current_size
        """
        return self._stats.copy()

    async def clear(self) -> None:
        """Clear all items from queue (for testing/admin)."""
        async with self._lock:
            self._queue.clear()
            self._stats["current_size"] = 0


# Global singleton instance (created per application)
_error_log_queue: Optional[ErrorLogQueue] = None


def get_error_log_queue() -> ErrorLogQueue:
    """Get or create the singleton error log queue."""
    global _error_log_queue
    if _error_log_queue is None:
        _error_log_queue = ErrorLogQueue()
    return _error_log_queue


class DurableErrorLogQueue:
    """Bounded SQLite retry spool on a private, persistent local volume.

    Reads are non-destructive: acknowledge only after PostgreSQL commits.
    Multiple application processes may replay the same IDs; repository replay
    is idempotent. No database connections or file I/O block the event loop.
    """

    def __init__(self, path: str, max_size: int = MAX_QUEUE_SIZE):
        from pathlib import Path

        self.path = Path(path)
        if max_size < 1:
            raise ValueError("Error spool size must be positive")
        self.max_size = max_size

    def _connect(self):
        import os
        import sqlite3

        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            pass
        # Never accept a symlink or a world/group-readable spool containing
        # diagnostic data. Windows ACLs are governed by the deployment.
        if self.path.is_symlink() or (os.name == "posix" and self.path.stat().st_mode & 0o077):
            raise PermissionError("Error spool must be a private regular file")
        connection = sqlite3.connect(self.path, timeout=1.0)
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS pending_errors "
                "(sequence INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)"
            )
            return connection
        except BaseException:
            connection.close()
            raise

    async def enqueue(self, payload: dict[str, Any]) -> bool:
        import json

        encoded = json.dumps(payload, default=str, separators=(",", ":"))
        # A malformed or enormous diagnostic cannot fill the retry volume.
        if len(encoded.encode("utf-8")) > 65536:
            logger.warning("Error spool rejected oversized diagnostic", extra={"trace_id": payload.get("trace_id")})
            return False

        def write() -> bool:
            from contextlib import closing

            with closing(self._connect()) as connection, connection:
                connection.execute("INSERT OR IGNORE INTO pending_errors(id, payload) VALUES (?, ?)",
                                   (str(payload["id"]), encoded))
                dropped = connection.execute(
                    "DELETE FROM pending_errors WHERE sequence IN "
                    "(SELECT sequence FROM pending_errors ORDER BY sequence DESC LIMIT -1 OFFSET ?)",
                    (self.max_size,),
                ).rowcount
                if dropped:
                    logger.warning("Error spool capacity exceeded", extra={"discarded": dropped})
                return True

        return await asyncio.to_thread(write)

    async def peek(self, limit: int = 20) -> list[dict[str, Any]]:
        import json

        def read():
            from contextlib import closing

            with closing(self._connect()) as connection:
                rows = connection.execute(
                    "SELECT payload FROM pending_errors ORDER BY sequence LIMIT ?", (limit,)
                ).fetchall()
                return [json.loads(row[0]) for row in rows]

        return await asyncio.to_thread(read)

    async def acknowledge(self, ids: list[str]) -> None:
        def remove():
            from contextlib import closing

            with closing(self._connect()) as connection, connection:
                connection.executemany("DELETE FROM pending_errors WHERE id = ?", [(value,) for value in ids])

        await asyncio.to_thread(remove)
