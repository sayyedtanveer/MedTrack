from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
import traceback
import uuid
from typing import Optional, Any, Dict
from urllib.parse import parse_qs

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.infrastructure.context.request_context import get_request_context
from backend.app.infrastructure.logging.logger import get_logger
from backend.app.infrastructure.logging.models import ErrorLogModel, ErrorCode
from backend.app.infrastructure.logging.repository import ErrorLogRepository
from backend.app.infrastructure.logging.error_queue import DurableErrorLogQueue
from sqlalchemy.exc import SQLAlchemyError

logger = get_logger(__name__)

# Sensitive fields to filter from request body and query parameters
SENSITIVE_BODY_FIELDS = {
    "password",
    "admin_password",
    "new_password",
    "old_password",
    "current_password",
    "confirm_password",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "api_key",
}

# Sensitive headers to filter
SENSITIVE_HEADERS = {
    "authorization",
    "cookie",
    "x-api-key",
}

# Maximum request body size to log (5KB)
MAX_REQUEST_BODY_SIZE = 5 * 1024


class ErrorLogger:
    """
    Centralized error logging service.
    
    Captures all exceptions with:
    - Traceback extraction (file name, line number, short stack)
    - Request details (method, path, body, headers, query params)
    - Sensitive data filtering (passwords, tokens, authorization)
    - Body truncation (5KB limit with flag)
    - Context enrichment (tenant_id, user_id, correlation_id)
    - Status code mapping to ErrorCode enum
    
    Implements hybrid async logging:
    1. Try immediate DB save
    2. If DB fails, queue to background task for retry
    
    Never blocks user response (silent failure + fallback queue).
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retry_queue: DurableErrorLogQueue | None = None,
    ) -> None:
        """
        Initialize error logger.
        
        Args:
            session_factory: AsyncSessionMaker from create_session_factory()
        """
        self._session_factory = session_factory
        self._repository = ErrorLogRepository(session_factory)
        self._retry_queue = retry_queue

    async def log_error(
        self, request: Request, exception: Exception, trace_id: str, *, http_status: int | None = None,
        read_request_body: bool = True,
    ) -> None:
        """
        Capture and persist an error to database.
        
        Orchestrates:
        1. Extract traceback (file_name, line_number, stack_trace)
        2. Extract request data (path, method, headers, body, query_params)
        3. Extract context (tenant_id, user_id, correlation_id)
        4. Determine status_code and error_code
        5. Filter sensitive data
        6. Truncate body if needed
        7. Save to database (with fallback queue on failure)
        
        Args:
            request: FastAPI Request object
            exception: Exception that was caught
            trace_id: Unique trace ID for this error (UUID string)
        """
        try:
            # Extract traceback information
            file_name, line_number, stack_trace = await self._extract_traceback(exception)

            # Extract request information
            path = request.url.path
            method = request.method
            ip_address = request.client.host if request.client else "unknown"

            # Extract and filter request body
            request_body, request_body_truncated = await self._extract_request_body(
                request, read_request_body=read_request_body
            )

            # Extract and filter query parameters
            query_params = await self._extract_query_params(request)

            # Extract and filter headers
            headers = self._extract_headers(request)

            # Extract context from ContextVars
            ctx = get_request_context()
            # Middleware runs in nested tasks; use the verified JWT snapshot on
            # shared request.state when ContextVars are not visible here.
            payload = getattr(request.state, "jwt_payload", None)
            payload = payload if isinstance(payload, dict) else {}
            tenant_id = self._safe_uuid(payload.get("tid") or ctx.tenant_id)
            user_id = self._safe_uuid(payload.get("sub") or ctx.user_id)

            # Determine status code and error code
            status_code, error_code = self._map_exception_to_status_and_code(exception)
            if http_status is not None and http_status >= 500:
                status_code, error_code = http_status, ErrorCode.INTERNAL_ERROR

            # For 5xx, print full traceback to logs to make debugging possible in dev/tests
            if status_code >= 500:
                logger.error(
                    "INTERNAL_ERROR captured",
                    extra={
                        "trace_id": trace_id,
                        "error_type": type(exception).__name__,
                        "error_message": str(exception),
                        "stack_trace": stack_trace,
                    },
                )

            # Build error log model
            error_log = ErrorLogModel(
                id=uuid.uuid4(),
                trace_id=uuid.UUID(trace_id),
                correlation_id=(getattr(request.state, "correlation_id", None) or ctx.correlation_id or "")[:36] or None,
                tenant_id=tenant_id,
                user_id=user_id,
                ip_address=ip_address,
                path=path,
                method=method,
                status_code=status_code,
                error_code=error_code.value,
                error_type=type(exception).__name__,
                error_message=(type(exception).__name__ if isinstance(exception, SQLAlchemyError) else str(exception))[:500],
                file_name=file_name,
                line_number=line_number,
                stack_trace=stack_trace,
                request_body=request_body,
                request_body_truncated=request_body_truncated,
                query_params=query_params,
                headers=headers,
                timestamp=datetime.now(timezone.utc),
            )

            # Capture a detached payload before a failed SQL transaction can
            # expire ORM attributes. Bound the DB attempt so an outage leaves
            # time for the durable fallback inside the response background task.
            payload = {column.key: getattr(error_log, column.key) for column in ErrorLogModel.__table__.columns}
            try:
                saved = await asyncio.wait_for(self._repository.save_error(error_log), timeout=2.0)
            except asyncio.TimeoutError:
                saved = None
            if not saved:
                await self._enqueue_error_log(payload)

        except Exception as exc:
            # CRITICAL: Error logger itself must never crash
            # Log the failure and continue
            logger.error(
                "Failed to log error",
                extra={
                    "error": str(exc),
                    "trace_id": trace_id,
                    "original_exception": type(exception).__name__,
                },
            )

    async def _extract_traceback(self, exception: Exception) -> tuple[Optional[str], Optional[int], Optional[str]]:
        """
        Extract file name, line number, and short stack trace from exception.
        
        Returns tuple of (file_name, line_number, stack_trace_string)
        where stack_trace is limited to 3-5 lines.
        """
        try:
            # The original exception is passed to a response background task;
            # format_exc() would otherwise return NoneType: None.
            if isinstance(exception, SQLAlchemyError):
                # SQLAlchemy exception strings may include SQL parameters and
                # credentials or business data. Keep frames and class only.
                tb = "".join(traceback.format_list(traceback.extract_tb(exception.__traceback__)))
                tb += type(exception).__name__
            else:
                tb = "".join(traceback.format_exception(type(exception), exception, exception.__traceback__))
            
            # Parse traceback to get file_name and line_number
            tb_lines = tb.split("\n")
            file_name = None
            line_number = None
            
            # Find the last frame (where exception occurred)
            for line in reversed(tb_lines):
                if line.startswith("  File "):
                    # Extract file and line info
                    try:
                        # Format: '  File "/path/to/file.py", line 123, in function'
                        parts = line.split(", ")
                        file_part = parts[0].replace('  File "', "").strip('"')
                        line_part = parts[1].replace("line ", "").strip()
                        
                        # Extract just filename from full path
                        file_name = file_part.split("\\")[-1].split("/")[-1]
                        line_number = int(line_part)
                        break
                    except (ValueError, IndexError):
                        continue

            # Build short stack trace (last 3-5 lines)
            stack_lines = tb_lines[-5:]  # Last 5 lines
            stack_trace = "\n".join(line for line in stack_lines if line.strip())
            
            return file_name, line_number, stack_trace if stack_trace else None

        except Exception as exc:
            logger.error("Failed to extract traceback", extra={"error": str(exc)})
            return None, None, None

    @staticmethod
    def _safe_uuid(value: Any) -> uuid.UUID | None:
        try:
            return uuid.UUID(str(value)) if value else None
        except (ValueError, TypeError, AttributeError):
            return None

    async def _extract_request_body(
        self, request: Request, *, read_request_body: bool = True
    ) -> tuple[Optional[str], bool]:
        """
        Extract request body from POST/PUT/PATCH requests.
        
        Returns:
            Tuple of (request_body_string, was_truncated)
            where request_body is JSON string limited to 5KB
        """
        try:
            # Only extract body for requests that typically have one
            if request.method not in ("POST", "PUT", "PATCH"):
                return None, False

            # Read body (can only be read once)
            try:
                # The outer request stream may have been consumed by FastAPI.
                # Never wait on it after sending a response. Only use cached bytes.
                if read_request_body:
                    body = await request.body()
                else:
                    if getattr(request.state, "error_log_body_truncated", False):
                        return "[request body omitted: exceeds logging limit]", True
                    body = getattr(request.state, "error_log_body", None)
                    if body is None:
                        body = getattr(request, "_body", None)
            except Exception as exc:
                # If some middleware/handler already consumed the stream,
                # do not treat it as an error here.
                if "Stream consumed" in str(exc):
                    return None, False
                raise
            
            if not body:
                return None, False

            # Do not truncate raw JSON before redaction: that can expose a
            # password when the truncated document is no longer valid JSON.
            if len(body) > MAX_REQUEST_BODY_SIZE:
                return "[request body omitted: exceeds logging limit]", True

            # Try to parse and filter if JSON
            try:
                body_dict = json.loads(body)
                filtered = self._filter_sensitive_fields(body_dict)
                result = json.dumps(filtered, default=str)
                if len(result.encode("utf-8")) > MAX_REQUEST_BODY_SIZE:
                    return "[request body omitted: exceeds logging limit]", True
                return result, False
            except (json.JSONDecodeError, UnicodeDecodeError):
                # Non-JSON bodies may contain credentials or uploaded files.
                return None, False

        except Exception as exc:
            logger.error("Failed to extract request body", extra={"error": str(exc)})
            return None, False

    async def _extract_query_params(self, request: Request) -> Optional[dict]:
        """
        Extract and filter query parameters.
        
        Returns JSON dict of query params with sensitive fields filtered out.
        """
        try:
            if not request.query_params:
                return None

            params_dict = dict(request.query_params)
            filtered = self._filter_sensitive_fields(params_dict)
            
            return filtered if filtered else None

        except Exception as exc:
            logger.error("Failed to extract query params", extra={"error": str(exc)})
            return None

    def _extract_headers(self, request: Request) -> Optional[dict]:
        """
        Extract and filter headers.
        
        Removes: Authorization, Cookie, X-API-Key
        Returns JSON dict of remaining headers.
        """
        try:
            if not request.headers:
                return None

            headers = dict(request.headers)
            filtered = {
                k: v
                for k, v in headers.items()
                if k.lower() not in SENSITIVE_HEADERS
            }
            
            return filtered if filtered else None

        except Exception as exc:
            logger.error("Failed to extract headers", extra={"error": str(exc)})
            return None

    def _filter_sensitive_fields(self, data: Any) -> Any:
        """
        Recursively filter sensitive fields from dict/list structures.
        
        Removes: password, token, secret, api_key, access_token, 
                 refresh_token, confirm_password
        Also handles key/value pair dicts where key's value is a sensitive word.
        """
        if isinstance(data, dict):
            # Check for key/value pair pattern: {"key": "token", "value": "..."}
            # If this dict has a "key" (or "name") field whose value is sensitive,
            # redact the corresponding "value" field
            key_field = data.get("key") or data.get("name") or data.get("field")
            if key_field and isinstance(key_field, str) and key_field.lower() in SENSITIVE_BODY_FIELDS:
                result = {}
                for k, v in data.items():
                    if k.lower() in ("value", "val", "data", "content"):
                        result[k] = "[REDACTED]"
                    elif k.lower() in SENSITIVE_BODY_FIELDS:
                        result[k] = "[REDACTED]"
                    else:
                        result[k] = self._filter_sensitive_fields(v)
                return result
            return {
                k: self._filter_sensitive_fields(v)
                if k.lower() not in SENSITIVE_BODY_FIELDS
                else "[REDACTED]"
                for k, v in data.items()
            }
        elif isinstance(data, list):
            return [self._filter_sensitive_fields(item) for item in data]
        else:
            return data

    def _map_exception_to_status_and_code(
        self, exception: Exception
    ) -> tuple[int, ErrorCode]:
        """
        Map exception type to HTTP status code and ErrorCode enum.

        Supports common exception types:
        - ValueError → 400 (VALIDATION_ERROR) unless auth-related
        - KeyError → 400 (VALIDATION_ERROR) unless auth-related
        - AttributeError → 500 (INTERNAL_ERROR)
        - PermissionError → 403 (FORBIDDEN)
        - FileNotFoundError → 404 (NOT_FOUND)
        - HTTPException with status_code → use that status code
        - All others → 500 (INTERNAL_ERROR)
        """
        from fastapi import HTTPException

        # Check for HTTPException first (highest priority)
        if isinstance(exception, HTTPException):
            status_code = exception.status_code
            # Map status code to ErrorCode
            if status_code == 400:
                return status_code, ErrorCode.VALIDATION_ERROR
            elif status_code == 401:
                return status_code, ErrorCode.AUTH_FAILED
            elif status_code == 403:
                return status_code, ErrorCode.FORBIDDEN
            elif status_code == 404:
                return status_code, ErrorCode.NOT_FOUND
            elif status_code == 409:
                return status_code, ErrorCode.CONFLICT
            else:
                return status_code, ErrorCode.INTERNAL_ERROR

        # A missing Python attribute is an implementation bug, not bad input.
        if isinstance(exception, AttributeError):
            return 500, ErrorCode.INTERNAL_ERROR

        # Check exception type and message
        exc_type = type(exception).__name__
        exc_msg = str(exception).lower()

        # Only treat clearly auth-related exceptions as 401.
        auth_keywords = ["auth", "jwt", "token", "credential"]
        is_auth_related = any(keyword in exc_type.lower() or keyword in exc_msg for keyword in auth_keywords)

        # Business-rule and validation exceptions should not be misclassified as auth failures.
        if is_auth_related:
            return 401, ErrorCode.AUTH_FAILED

        if isinstance(exception, ValueError):
            return 400, ErrorCode.VALIDATION_ERROR
        elif isinstance(exception, KeyError):
            return 400, ErrorCode.VALIDATION_ERROR
        elif isinstance(exception, PermissionError):
            return 403, ErrorCode.FORBIDDEN
        elif isinstance(exception, FileNotFoundError):
            return 404, ErrorCode.NOT_FOUND

        # Default: unhandled exception
        return 500, ErrorCode.INTERNAL_ERROR

    async def _enqueue_error_log(self, payload: dict[str, Any]) -> None:
        """Fallback to the configured durable local spool."""
        try:
            queued = self._retry_queue is not None and await self._retry_queue.enqueue(payload)
            if not queued:
                logger.warning("Error log could not be persisted or queued",
                               extra={"trace_id": str(payload["trace_id"])})
        except Exception as exc:
            logger.error("Error spool write failed", extra={"trace_id": str(payload["trace_id"]),
                                                          "error_type": type(exc).__name__})

    async def replay_pending_errors(self) -> int:
        if self._retry_queue is None:
            return 0
        payloads = await self._retry_queue.peek()
        if not payloads:
            return 0
        await asyncio.wait_for(self._repository.replay_errors(payloads), timeout=5.0)
        await self._retry_queue.acknowledge([str(payload["id"]) for payload in payloads])
        return len(payloads)

    async def run_retry_worker(self) -> None:
        """Retry failed persistence in bounded batches, backing off on outages."""
        delay = 5.0
        while True:
            try:
                count = await self.replay_pending_errors()
                delay = 0.25 if count else 5.0
            except Exception as exc:
                logger.warning("Error log replay unavailable", extra={"error_type": type(exc).__name__})
                delay = min(max(delay * 2, 5.0), 60.0)
            await asyncio.sleep(delay)
