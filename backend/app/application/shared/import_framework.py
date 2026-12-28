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
from sqlalchemy import insert, select, update, text
from sqlalchemy.exc import DBAPIError, DataError, IntegrityError
from sqlalchemy.orm import raiseload

from backend.app.infrastructure.persistence.models.import_models import (
    ImportSessionModel, ImportSessionRowModel,
)

logger = logging.getLogger(__name__)
BATCH_SIZE = 100
CREATE_NEW = "CREATE_NEW"
UPDATE_EXISTING = "UPDATE_EXISTING"
MODES = {CREATE_NEW, UPDATE_EXISTING}
CREATE_STRATEGIES = {"SKIP", "ALLOW_DUPLICATES", "FAIL_IMPORT"}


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
    # Excel columns map to existing DB fields, not user-supplied identifiers.
    export_fields: dict[str, str]

    @staticmethod
    def _check_mode(mode: str) -> None:
        if mode not in MODES:
            raise ValueError("Invalid import mode. Choose Import new or Update existing.")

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
            ("System codes", "New records receive codes from the existing Number Series. Do not provide a code or ID."),
        ]

    async def validate_row(self, row_data: dict) -> list[dict]:
        raise NotImplementedError

    def make_values(self, row_data: dict, code: str) -> dict:
        raise NotImplementedError

    def generate_template(self, mode: str = CREATE_NEW, records=()) -> bytes:
        self._check_mode(mode)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Data"
        columns = self.get_template_columns()
        if mode == UPDATE_EXISTING:
            columns = ["Code*"] + columns
        ws.append(columns)
        for record in records:
            ws.append(list(record))
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        instructions = wb.create_sheet(title="Instructions")
        instructions.append(["Topic", "Details"])
        for topic, detail in self.get_instructions():
            instructions.append([topic, detail])
        if mode == UPDATE_EXISTING:
            instructions.append(["Update existing", "Keep the exported Code* unchanged. Delete rows you do not want to update. No new records will be created."])
        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    async def download_template(self, mode: str = CREATE_NEW) -> bytes:
        self._check_mode(mode)
        if mode == CREATE_NEW:
            return await asyncio.to_thread(self.generate_template)
        columns = [self.model.code] + [getattr(self.model, self.export_fields[c]) for c in self.get_template_columns()]
        rows = (await self.session.execute(select(*columns).where(
            self.model.tenant_id == self.tenant_id, self.model.is_deleted.is_(False)
        ).order_by(self.model.code))).all()
        return await asyncio.to_thread(self.generate_template, mode, rows)

    def _canonical_data(self, data: dict, mode: str) -> dict:
        # Old Excel templates may contain a Code or ID. Create mode never
        # trusts any of these values; only approved data columns are stored.
        fields = {k: data.get(k) for k in self.get_template_columns() if k in data}
        if "Name*" not in fields and "Name" in data:
            fields["Name*"] = data["Name"]
        if mode == UPDATE_EXISTING:
            fields["Code*"] = row_code(data)
        return fields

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

    async def parse_and_store_preview(self, file_content: bytes, mode: str = CREATE_NEW) -> uuid.UUID:
        self._check_mode(mode)
        # Parsing a large workbook must not block the async API event loop.
        parsed = await asyncio.to_thread(self._parse_xlsx, file_content)
        if not parsed:
            raise ValueError("The Excel file contains no records.")
        import_session = ImportSessionModel(
            tenant_id=self.tenant_id, user_id=self.user_id, module=self.module_name,
            status="PREVIEW", duplicate_strategy=mode, total_rows=len(parsed), valid_rows=0, error_rows=0,
        )
        self.session.add(import_session)
        await self.session.flush()
        records = []
        for number, original in parsed:
            data = self._canonical_data(original, mode)
            errors = await self.validate_row(data)
            if mode == UPDATE_EXISTING:
                if not row_code(data):
                    errors.append(issue("Code*", "", "Existing system code is required for an update"))
                if cell_text(original.get("Code")) and cell_text(original.get("Code*")) and cell_text(original["Code"]) != cell_text(original["Code*"]):
                    errors.append(issue("Code*", "", "Conflicting Code and Code* columns; use the exported update template"))
            records.append(ImportSessionRowModel(
                session_id=import_session.id, row_number=number, is_valid=not errors,
                data_json=data, errors_json=errors,
            ))
        if mode == UPDATE_EXISTING:
            await self._validate_update_targets(records)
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

    @staticmethod
    def _identity_keys(data: dict) -> list[tuple[str, str]]:
        # Exact normalized matches, not fuzzy similarity. Shared contact
        # details or company names can be legitimate, so these are warnings.
        name = " ".join(row_name(data).casefold().split())
        gst = cell_text(data.get("GST Number")).upper()
        email = cell_text(data.get("Email")).casefold()
        phone = re.sub(r"[^0-9]", "", cell_text(data.get("Phone")))
        keys = [("GST Number", gst), ("Email", email)]
        if name and phone:
            keys.append(("Name and Phone", name + "|" + phone))
        keys.append(("Name", name))
        return [(column, value) for column, value in keys if value]

    async def _identity_index(self, rows=None) -> dict:
        """One tenant-scoped, narrow read, not a DB query for every Excel row."""
        needed = {key for row in rows or () for key in self._identity_keys(row.data_json)}
        if not needed:
            return {}
        gst = getattr(self.model, self.export_fields["GST Number"])
        stmt = select(self.model.code, self.model.name, self.model.email, self.model.phone, gst).where(
            self.model.tenant_id == self.tenant_id, self.model.is_deleted.is_(False)
        ).order_by(self.model.code)
        index = {}
        # Stream only five columns while retaining candidate matches.
        result = await self.session.stream(stmt.execution_options(yield_per=1000))
        try:
            async for code, name, email, phone, gst_value in result:
                data = {"Name*": name, "Email": email, "Phone": phone, "GST Number": gst_value}
                for key in self._identity_keys(data):
                    if key in needed:
                        index.setdefault(key, ("record", code))
        finally:
            await result.close()
        return index

    def _duplicate_issue(self, data, existing, added=None, kind="warning"):
        for key in self._identity_keys(data):
            match = existing.get(key) or (added or {}).get(key)
            if match:
                source, value = match
                if source == "record":
                    reason = f"Potential duplicate: {key[0]} matches existing record {value}"
                else:
                    reason = f"Potential duplicate: {key[0]} matches Excel row {value}"
                return issue(key[0], row_name(data) if key[0].startswith("Name") else data.get(key[0]), reason, kind)
        return None

    async def _validate_update_targets(self, rows):
        existing = await self._existing_codes(rows)
        seen = set()
        for row in rows:
            if not row.is_valid:
                continue
            code = row_code(row.data_json)
            error = None
            if not code or code not in existing or existing[code]:
                error = issue("Code*", code, "Existing code not found or record was deleted; updates cannot create new records")
            elif code in seen:
                error = issue("Code*", code, "Code is repeated in this file; keep one update per record")
            if error:
                row.is_valid = False
                row.errors_json = [error]
            else:
                seen.add(code)

    async def preview_result(self, session_id: uuid.UUID) -> dict:
        record = await self._get_session(session_id)
        if record is None:
            raise ValueError("Import session not found")
        failed = await self._rows(session_id, False)
        issues = [self._issue_row(r) for r in failed]
        duplicates = []
        if record.duplicate_strategy == CREATE_NEW:
            valid = await self._rows(session_id, True)
            existing = await self._identity_index(valid)
            earlier = {}
            for row in valid:
                warning = self._duplicate_issue(row.data_json, existing, earlier)
                if warning:
                    duplicates.append(self._issue_row(row, [warning]))
                for key in self._identity_keys(row.data_json):
                    earlier.setdefault(key, ("row", row.row_number))
        return {"session_id": str(session_id), "total_rows": record.total_rows,
                "valid_rows": record.valid_rows, "error_rows": record.error_rows,
                "mode": record.duplicate_strategy, "potential_duplicates": len(duplicates),
                "issues": sorted(issues + duplicates, key=lambda r: r["row_number"])}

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

    async def _apply_batch(self, rows, identity_index, mode, strategy, code_service):
        """Keep successful batches; isolate row-specific failures by savepoint."""
        outcomes = []
        added = {}
        table = self.model.__table__
        try:
            async with self.session.begin_nested():
                for row in rows:
                    data = row.data_json
                    if mode == CREATE_NEW:
                        duplicate = self._duplicate_issue(data, identity_index, added, "skipped")
                        if duplicate and strategy == "FAIL_IMPORT":
                            raise ImportBlocked(row.row_number, {**duplicate, "kind": "failed"})
                        if duplicate and strategy == "SKIP":
                            outcomes.append((row, "skipped", [duplicate]))
                            continue
                        try:
                            code = await code_service.generate_for_entity(
                                tenant_id=self.tenant_id, entity_type=self.entity_type,
                                entity_name=row_name(data), user_id=self.user_id,
                            )
                        except ValueError as exc:
                            reason = str(exc)
                            if "Auto-generation is disabled" in reason:
                                reason = "Auto-generation is disabled in Settings → Number Series. Enable it and retry this row."
                            raise RowRejected(issue("Code", "", reason)) from exc
                        if len(code) > 50:
                            raise RowRejected(issue("Code", code, "Generated code exceeds 50 characters"))
                        # Persist inside the same savepoint so the existing
                        # number-series collision check sees this record.
                        await self.session.execute(insert(table), self.make_values(data, code))
                        await self.session.flush()
                        for key in self._identity_keys(data):
                            added.setdefault(key, ("row", row.row_number))
                        outcomes.append((row, "inserted", []))
                    else:
                        code = row_code(data)
                        values = self.make_values(data, code)
                        fields = {self.export_fields[k] for k in data if k in self.export_fields}
                        patch = {k: v for k, v in values.items()
                                 if (k in fields or k == "updated_by")
                                 and not (v is None and k in self.preserve_on_blank)}
                        result = await self.session.execute(update(table).where(
                            table.c.tenant_id == self.tenant_id, table.c.code == code,
                            table.c.is_deleted.is_(False)
                        ).values(**patch))
                        if result.rowcount != 1:
                            raise RowRejected(issue("Code*", code, "Existing record not found or deleted; no new record was created"))
                        outcomes.append((row, "updated", []))
        except (RowRejected, DBAPIError) as exc:
            details = exc.details if isinstance(exc, RowRejected) else self._db_issue(exc, rows[0].data_json)
            if details is None:
                raise
            if len(rows) > 1:
                middle = len(rows) // 2
                first = await self._apply_batch(rows[:middle], identity_index, mode, strategy, code_service)
                second = await self._apply_batch(rows[middle:], identity_index, mode, strategy, code_service)
                return first + second
            if strategy == "FAIL_IMPORT" and isinstance(exc, DBAPIError) and (
                getattr(exc.orig, "sqlstate", None) == "23505" or "UNIQUE constraint failed" in str(exc.orig)
            ):
                raise ImportBlocked(rows[0].row_number, details) from exc
            return [(rows[0], "failed", [details])]
        # Merge matches only after the savepoint succeeds; a failed first row
        # must not cause a later valid row with the same name to be skipped.
        for key, match in added.items():
            identity_index.setdefault(key, match)
        return outcomes

    async def execute_import(self, session_id: uuid.UUID, duplicate_strategy: str) -> dict:
        started = datetime.now(timezone.utc)
        record = await self._get_session(session_id, lock=True)
        if record is None:
            raise ValueError("Import session not found")
        if record.status != "PREVIEW":
            raise ValueError(f"Session is in {record.status} status, cannot import.")
        mode = record.duplicate_strategy
        if mode not in MODES:
            raise ValueError("This preview uses an older import format. Please upload the file again.")
        if mode == CREATE_NEW and duplicate_strategy not in CREATE_STRATEGIES:
            raise ValueError("Choose a new-record duplicate strategy or start an Update existing import.")
        if mode == UPDATE_EXISTING and duplicate_strategy != "UPDATE":
            raise ValueError("Select Update existing to confirm this preview.")
        # Serialize only imports of this tenant/module. No global locks or
        # changes to manual creation workflows. Recheck matches after locking.
        if self.session.get_bind().dialect.name == "postgresql":
            await self.session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                                       {"key": f"master-import:{self.tenant_id}:{self.module_name}"})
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
        identity_index = await self._identity_index(valid) if mode == CREATE_NEW else {}
        if mode == UPDATE_EXISTING:
            await self._validate_update_targets(valid)
            rejected = [row for row in valid if not row.is_valid]
            valid = [row for row in valid if row.is_valid]
            invalid.extend(rejected)
            preview_issues.extend(self._issue_row(r) for r in rejected)

        if mode == CREATE_NEW and duplicate_strategy == "FAIL_IMPORT":
            earlier = {}
            conflicts = []
            for row in valid:
                duplicate = self._duplicate_issue(row.data_json, identity_index, earlier, "failed")
                if duplicate:
                    conflicts.append(self._issue_row(row, [duplicate]))
                for key in self._identity_keys(row.data_json):
                    earlier.setdefault(key, ("row", row.row_number))
            if conflicts:
                return {"status": "blocked", "session_id": str(session_id), "total_rows": total,
                        "inserted": 0, "updated": 0, "skipped": 0,
                        "failed": len(invalid) + len(conflicts), "not_imported": len(valid) - len(conflicts),
                        "issues": sorted(preview_issues + conflicts, key=lambda r: r["row_number"])}

        from backend.app.application.inventory.services.item_code_service import ItemCodeService
        code_service = ItemCodeService(self.session)
        outcomes = []
        try:
            for i in range(0, len(valid), BATCH_SIZE):
                outcomes += await self._apply_batch(valid[i:i+BATCH_SIZE], identity_index, mode, duplicate_strategy, code_service)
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
        record.duplicate_strategy = f"{mode}:{duplicate_strategy}" if mode == CREATE_NEW else mode
        record.valid_rows = counts["inserted"] + counts["updated"]
        record.error_rows = failed
        record.duration_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
        await self.session.commit()
        return {"status": "success", "session_id": str(session_id), "total_rows": total,
                "inserted": counts["inserted"], "updated": counts["updated"], "skipped": counts["skipped"],
                "failed": failed, "not_imported": 0, "issues": sorted(issues, key=lambda r: r["row_number"])}
