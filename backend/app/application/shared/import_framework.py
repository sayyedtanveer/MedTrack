"""Two-stage Excel imports with scoped previews and row-level outcomes."""
from __future__ import annotations

import asyncio
import io
import logging
import math
import re
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from typing import Any, Optional

import openpyxl
from sqlalchemy import insert, select, update
from sqlalchemy.exc import DBAPIError, DataError, IntegrityError
from sqlalchemy.orm import raiseload

from backend.app.infrastructure.persistence.models.import_models import (
    ImportSessionModel, ImportSessionRowModel,
)

logger = logging.getLogger(__name__)
BATCH_SIZE = 100
STRATEGIES = {"SKIP", "UPDATE", "FAIL_IMPORT"}


def cell_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def issue(column: str, value: Any, reason: str, kind: str = "failed") -> dict:
    # Display only the affected value, not raw SQL, and bound pathological cells.
    return {"column": column, "value": cell_text(value)[:500], "error": reason, "kind": kind}


def row_code(data: dict) -> str:
    return cell_text(data.get("Code") if data.get("Code") is not None else data.get("Code*"))


def row_name(data: dict) -> str:
    return cell_text(data.get("Name*") if data.get("Name*") is not None else data.get("Name"))


def text_errors(data: dict, lengths: dict[str, int]) -> list[dict]:
    errors = []
    for column, limit in lengths.items():
        value = cell_text(data.get(column))
        if len(value) > limit:
            errors.append(issue(column, value, f"Maximum {limit} characters allowed"))
    return errors


def common_errors(data: dict, lengths: dict[str, int]) -> list[dict]:
    errors = text_errors(data, lengths)
    code, name = row_code(data), row_name(data)
    if len(code) > 50:
        errors.append(issue("Code", code, "Code exceeds 50 characters"))
    if not name:
        errors.append(issue("Name*", name, "Name is mandatory"))
    elif len(name) > 255:
        errors.append(issue("Name*", name, "Name exceeds 255 characters"))
    email = cell_text(data.get("Email"))
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        errors.append(issue("Email", email, "Invalid email format"))
    gst = cell_text(data.get("GST Number")).upper()
    if gst and not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", gst):
        errors.append(issue("GST Number", data.get("GST Number"), "Invalid GST format"))
    return errors


class RowRejected(ValueError):
    def __init__(self, details: dict):
        self.details = details
        super().__init__(details["error"])


class ImportBlocked(Exception):
    def __init__(self, row_number: int, details: dict):
        self.row_number = row_number
        self.details = details


class BaseImportService:
    model: Any
    entity_type: str
    preserve_on_blank: frozenset[str] = frozenset()

    def __init__(self, session, tenant_id: uuid.UUID, user_id: uuid.UUID):
        self.session = session
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.module_name = "BASE"

    def get_template_columns(self) -> list[str]:
        raise NotImplementedError

    def get_instructions(self) -> list[tuple[str, str]]:
        return [
            ("Mandatory Fields", "Ensure all mandatory columns are filled."),
            ("Duplicate Handling", "Choose Skip, Update, or Fail when confirming import."),
        ]

    async def validate_row(self, row_data: dict) -> list[dict]:
        raise NotImplementedError

    def make_values(self, row_data: dict, code: str) -> dict:
        raise NotImplementedError

    def generate_template(self) -> bytes:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Data"
        ws.append(self.get_template_columns())
        instructions = wb.create_sheet(title="Instructions")
        instructions.append(["Topic", "Details"])
        for topic, detail in self.get_instructions():
            instructions.append([topic, detail])
        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    @staticmethod
    def _parse_xlsx(file_content: bytes) -> list[tuple[int, dict]]:
        try:
            wb = openpyxl.load_workbook(io.BytesIO(file_content), data_only=True, read_only=True)
        except Exception as exc:
            raise ValueError("Unable to read the Excel file. Please upload a valid .xlsx template.") from exc
        try:
            ws = wb["Data"] if "Data" in wb.sheetnames else wb.active
            rows = ws.iter_rows(values_only=True)
            headers = [cell_text(c) if c is not None else f"Column_{i}" for i, c in enumerate(next(rows, ()))]
            if not ({"Name", "Name*"} & set(headers)):
                raise ValueError("Missing Name* column. Use the downloaded import template.")
            if len(headers) != len(set(headers)):
                raise ValueError("Duplicate column headers. Use the downloaded import template.")
            parsed = []
            for number, row in enumerate(rows, start=2):
                if all(c is None or cell_text(c) == "" for c in row):
                    continue
                data = {}
                for h, value in zip(headers, row):
                    if isinstance(value, (date, datetime)):
                        value = value.isoformat()
                    elif isinstance(value, float) and not math.isfinite(value):
                        value = str(value)
                    elif isinstance(value, str):
                        value = value.strip()
                    elif value is not None and not isinstance(value, (int, float, bool)):
                        value = str(value)
                    data[h] = value
                parsed.append((number, data))
            return parsed
        finally:
            wb.close()

    async def parse_and_store_preview(self, file_content: bytes) -> uuid.UUID:
        # Parsing a large workbook must not block the async API event loop.
        parsed = await asyncio.to_thread(self._parse_xlsx, file_content)
        if not parsed:
            raise ValueError("The Excel file contains no records.")
        import_session = ImportSessionModel(
            tenant_id=self.tenant_id, user_id=self.user_id, module=self.module_name,
            status="PREVIEW", total_rows=len(parsed), valid_rows=0, error_rows=0,
        )
        self.session.add(import_session)
        await self.session.flush()
        records = []
        for number, data in parsed:
            errors = await self.validate_row(data)
            records.append(ImportSessionRowModel(
                session_id=import_session.id, row_number=number, is_valid=not errors,
                data_json=data, errors_json=errors,
            ))
        import_session.error_rows = sum(not r.is_valid for r in records)
        import_session.valid_rows = len(records) - import_session.error_rows
        self.session.add_all(records)
        await self.session.commit()
        return import_session.id

    async def _get_session(self, session_id: uuid.UUID, lock: bool = False):
        stmt = select(ImportSessionModel).options(raiseload(ImportSessionModel.rows)).where(
            ImportSessionModel.id == session_id,
            ImportSessionModel.tenant_id == self.tenant_id,
            ImportSessionModel.user_id == self.user_id,
            ImportSessionModel.module == self.module_name,
        )
        if lock:
            stmt = stmt.with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def _rows(self, session_id: uuid.UUID, valid: Optional[bool] = None):
        stmt = select(ImportSessionRowModel).options(raiseload(ImportSessionRowModel.session)).where(
            ImportSessionRowModel.session_id == session_id
        ).order_by(ImportSessionRowModel.row_number)
        if valid is not None:
            stmt = stmt.where(ImportSessionRowModel.is_valid.is_(valid))
        return (await self.session.execute(stmt)).scalars().all()

    @staticmethod
    def _issue_row(row, errors=None):
        return {
            "row_number": row.row_number, "code": row_code(row.data_json)[:100],
            "name": row_name(row.data_json)[:255],
            "errors": row.errors_json if errors is None else errors,
        }

    async def preview_result(self, session_id: uuid.UUID) -> dict:
        record = await self._get_session(session_id)
        if record is None:
            raise ValueError("Import session not found")
        failed = await self._rows(session_id, False)
        return {"session_id": str(session_id), "total_rows": record.total_rows,
                "valid_rows": record.valid_rows, "error_rows": record.error_rows,
                "issues": [self._issue_row(r) for r in failed]}

    @staticmethod
    def _report_xlsx(rows: list[tuple[int, dict, list]]) -> bytes:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Errors"
        keys = list(rows[0][1])
        # A separate, template-compatible sheet permits retrying failed records
        # once corrected, without duplicating a row that has multiple errors.
        retry = wb.create_sheet("Data")
        retry.append(keys)
        ws.append(["Original Row Number"] + keys + ["Status", "Error Column", "Error Value", "Error Message"])
        for sheet in (ws, retry):
            for cell in sheet[1]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        for number, data, errors in rows:
            if any(err.get("kind", "failed") != "skipped" for err in errors):
                retry.append([data.get(k, "") for k in keys])
                for cell in retry[retry.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            for err in errors:
                ws.append([number] + [data.get(k, "") for k in keys] + [
                    err.get("kind", "failed"), err.get("column", ""),
                    err.get("value", ""), err.get("error", ""),
                ])
                # Excel must not execute uploaded data as formulas in reports.
                for cell in ws[ws.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    async def generate_error_report(self, session_id: uuid.UUID) -> Optional[bytes]:
        if await self._get_session(session_id) is None:
            return None
        rows = await self._rows(session_id, False)
        if not rows:
            return None
        return await asyncio.to_thread(self._report_xlsx, [
            (r.row_number, r.data_json, r.errors_json) for r in rows
        ])

    async def _existing_codes(self, rows) -> dict[str, bool]:
        """Include deleted records for uniqueness, but never update them."""
        codes = sorted({row_code(r.data_json) for r in rows if row_code(r.data_json)})
        existing = {}
        for i in range(0, len(codes), 1000):
            result = await self.session.execute(select(self.model.code, self.model.is_deleted).where(
                self.model.tenant_id == self.tenant_id, self.model.code.in_(codes[i:i+1000])
            ))
            existing.update(result.all())
        return existing

    @staticmethod
    def _db_issue(exc: DBAPIError, data: dict) -> Optional[dict]:
        # Only known record-level errors are isolatable. Do not hide outages,
        # programming errors, deadlocks or unexpected database failures.
        state = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if state == "23505" or (isinstance(exc, IntegrityError) and "UNIQUE constraint failed" in str(exc.orig)):
            # asyncpg's adapter stores the underlying exception as __cause__.
            constraint = getattr(exc.orig, "constraint_name", None) or getattr(getattr(exc.orig, "__cause__", None), "constraint_name", None)
            if constraint in {"uq_client_tenant_code", "uq_suppliers_tenant_code"} or "tenant_id, sales_clients.code" in str(exc.orig) or "tenant_id, suppliers.code" in str(exc.orig):
                return issue("Code", row_code(data), "Duplicate code already exists")
            return issue("Row", "", "A unique value conflicts with an existing record")
        if state == "22001":
            return issue("Row", "", "A field exceeds its database length limit")
        if state == "22003":
            return issue("Row", "", "A numeric field exceeds its allowed range")
        if isinstance(exc, IntegrityError) and (state or "").startswith("23"):
            return issue("Row", "", "Record violates a database constraint; verify the required fields and references")
        if isinstance(exc, DataError) and (state or "").startswith("22"):
            return issue("Row", "", "A value is not in the expected database format")
        return None

    async def _apply_batch(self, rows, existing, strategy, code_service):
        """Fast path: one savepoint/batched INSERT for normal explicit-code rows.
        Retry smaller batches only if a specific record-level error occurs.
        """
        local = dict(existing)
        outcomes = []
        inserts = []
        table = self.model.__table__

        async def flush_inserts():
            if inserts:
                await self.session.execute(insert(table), inserts)
                inserts.clear()

        try:
            async with self.session.begin_nested():
                for row in rows:
                    data = row.data_json
                    code = row_code(data)
                    if not code:
                        await flush_inserts()
                        try:
                            code = await code_service.generate_for_entity(
                                tenant_id=self.tenant_id, entity_type=self.entity_type,
                                entity_name=row_name(data), user_id=self.user_id,
                            )
                        except ValueError as exc:
                            raise RowRejected(issue("Code", "", str(exc))) from exc
                        if len(code) > 50:
                            raise RowRejected(issue("Code", code, "Generated code exceeds 50 characters"))
                    if code in local:
                        reason = "Code belongs to a deleted record" if local[code] else "Duplicate code already exists"
                        details = issue("Code", code, reason, "skipped")
                        if strategy == "FAIL_IMPORT":
                            raise ImportBlocked(row.row_number, {**details, "kind": "failed"})
                        if strategy == "SKIP":
                            outcomes.append((row, "skipped", [details]))
                            continue
                        if local[code]:
                            outcomes.append((row, "failed", [{**details, "kind": "failed"}]))
                            continue
                        await flush_inserts()
                        values = self.make_values(data, code)
                        patch = {k: v for k, v in values.items()
                                 if k not in {"tenant_id", "code", "created_by"}
                                 and not (v is None and k in self.preserve_on_blank)}
                        result = await self.session.execute(update(table).where(
                            table.c.tenant_id == self.tenant_id, table.c.code == code,
                            table.c.is_deleted.is_(False)
                        ).values(**patch))
                        if result.rowcount != 1:
                            raise RowRejected(issue("Code", code, "Existing record changed during import; retry this row"))
                        outcomes.append((row, "updated", []))
                    else:
                        inserts.append(self.make_values(data, code))
                        local[code] = False
                        outcomes.append((row, "inserted", []))
                await flush_inserts()
                await self.session.flush()
        except (RowRejected, DBAPIError) as exc:
            details = exc.details if isinstance(exc, RowRejected) else self._db_issue(exc, rows[0].data_json)
            if details is None:
                raise
            if len(rows) > 1:
                middle = len(rows) // 2
                first = await self._apply_batch(rows[:middle], existing, strategy, code_service)
                second = await self._apply_batch(rows[middle:], existing, strategy, code_service)
                return first + second
            if strategy == "FAIL_IMPORT" and isinstance(exc, DBAPIError) and (
                getattr(exc.orig, "sqlstate", None) == "23505" or "UNIQUE constraint failed" in str(exc.orig)
            ):
                raise ImportBlocked(rows[0].row_number, details) from exc
            if isinstance(exc, DBAPIError) and details["column"] == "Code" and row_code(rows[0].data_json):
                # Another transaction may have inserted this code after our
                # initial lookup. Respect the user's explicit duplicate policy.
                current = await self._existing_codes(rows)
                if current and row_code(rows[0].data_json) not in existing:
                    existing.update(current)
                    return await self._apply_batch(rows, existing, strategy, code_service)
            return [(rows[0], "failed", [details])]
        existing.update(local)
        return outcomes

    async def execute_import(self, session_id: uuid.UUID, duplicate_strategy: str) -> dict:
        if duplicate_strategy not in STRATEGIES:
            raise ValueError("Invalid duplicate handling strategy")
        started = datetime.now(timezone.utc)
        record = await self._get_session(session_id, lock=True)
        if record is None:
            raise ValueError("Import session not found")
        if record.status != "PREVIEW":
            raise ValueError(f"Session is in {record.status} status, cannot import.")
        valid = await self._rows(session_id, True)
        invalid = await self._rows(session_id, False)
        # A previously saved preview may predate stricter validation. Recheck
        # it so a stale invalid value cannot abort the confirm transaction.
        eligible = []
        for row in valid:
            errors = await self.validate_row(row.data_json)
            if errors:
                row.is_valid = False
                row.errors_json = errors
                invalid.append(row)
            else:
                eligible.append(row)
        valid = eligible
        preview_issues = [self._issue_row(r) for r in invalid]
        valid_lookup = {r.row_number: self._issue_row(r, []) for r in valid}
        total = record.total_rows
        existing = await self._existing_codes(valid)
        if duplicate_strategy == "FAIL_IMPORT":
            seen = set(existing)
            conflicts = []
            for row in valid:
                code = row_code(row.data_json)
                if code and code in seen:
                    conflicts.append(self._issue_row(row, [issue("Code", code, "Duplicate code found; entire import was stopped")]))
                if code:
                    seen.add(code)
            if conflicts:
                return {"status": "blocked", "session_id": str(session_id), "total_rows": total,
                        "inserted": 0, "updated": 0, "skipped": 0, "failed": len(invalid) + len(conflicts),
                        "not_imported": len(valid) - len(conflicts), "issues": preview_issues + conflicts}

        from backend.app.application.inventory.services.item_code_service import ItemCodeService
        code_service = ItemCodeService(self.session)
        outcomes = []
        try:
            for i in range(0, len(valid), BATCH_SIZE):
                outcomes += await self._apply_batch(valid[i:i+BATCH_SIZE], existing, duplicate_strategy, code_service)
        except ImportBlocked as exc:
            await self.session.rollback()
            affected = {**valid_lookup[exc.row_number], "errors": [exc.details]}
            return {"status": "blocked", "session_id": str(session_id), "total_rows": total,
                    "inserted": 0, "updated": 0, "skipped": 0, "failed": len(invalid)+1,
                    "not_imported": len(valid)-1, "issues": preview_issues + [affected]}
        counts = Counter(status for _, status, _ in outcomes)
        issues = preview_issues
        for row, status, errors in outcomes:
            if errors:
                row.is_valid = False
                row.errors_json = errors
                issues.append(self._issue_row(row))
        failed = len(invalid) + counts["failed"]
        record.status = "COMPLETED"
        record.duplicate_strategy = duplicate_strategy
        record.valid_rows = counts["inserted"] + counts["updated"]
        record.error_rows = failed
        record.duration_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
        await self.session.commit()
        return {"status": "success", "session_id": str(session_id), "total_rows": total,
                "inserted": counts["inserted"], "updated": counts["updated"], "skipped": counts["skipped"],
                "failed": failed, "not_imported": 0, "issues": sorted(issues, key=lambda r: r["row_number"])}
