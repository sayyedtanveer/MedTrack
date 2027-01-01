from dataclasses import asdict
from datetime import date
import json
import re
import time
from typing import Annotated, AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.exc import DBAPIError
from starlette.concurrency import run_in_threadpool

from backend.app.application.assistant.diagnostics import DIAGNOSTICS, QueryDiagnosticEvent, now_iso
from backend.app.application.assistant.query_executor import execute_query_spec
from backend.app.application.assistant.query_planner import plan_query
from backend.app.application.assistant.record_queries import RECORDS, assistant_records, pending_sales_orders
from backend.app.application.assistant.response_builder import build_response_payload
from backend.app.application.assistant.service import ALGORITHM, REPORT_PAGE_SIZE, TENANT_SCOPE, AssistantService
from backend.app.application.finance.catalog_sales_report import catalog_sales_report
from backend.app.application.finance.reporting_service import ReportingService
from backend.app.application.rbac.service import get_effective_role_permissions, normalize_role_name
from backend.app.domain.assistant.intent import normalize
from backend.app.domain.assistant.language import parse_command, parse_metric_request
from backend.app.domain.assistant.query_parser import parse_natural_query
from backend.app.domain.assistant.query_spec import OperationType, QuerySpec
from backend.app.domain.assistant.registry import REGISTRY, Action
from backend.app.domain.shared.permissions import Permission
from backend.app.domain.tenant.value_objects.role import Role
from backend.app.infrastructure.assistant.speech import (
    MAX_PCM_BYTES,
    VoiceLanguage,
    VoiceUnavailableError,
    transcribe,
    voice_models,
)
from backend.app.infrastructure.persistence.repositories.assistant_repository import AssistantRepository
from backend.app.interfaces.api.v1.dependencies.auth import (
    get_current_role,
    get_current_tenant_id,
    get_current_user_id,
    get_current_user_payload,
)
from backend.app.interfaces.api.v1.dependencies.permissions import require_permission
from backend.app.interfaces.api.v1.schemas.assistant_schemas import (
    AssistantAdminResponse,
    AssistantClarificationRequest,
    AssistantCommandRequest,
    AssistantModelResponse,
    AssistantResponse,
    AssistantTranscript,
    AssistantVoiceOptions,
    KnowledgeRequest,
    ReviewRequest,
)
from backend.app.middleware.rate_limiting import limiter

router = APIRouter(prefix="/assistant", tags=["Smart Assistant"])
ACTION_PERMISSIONS = {
    "sales": Permission.SALES_READ,
    "sales_summary": Permission.SALES_READ,
    "clients": Permission.SALES_READ,
    "inventory": Permission.INVENTORY_READ,
    "manufacturing": Permission.MANUFACTURING_READ,
    "work_progress": Permission.MANUFACTURING_READ,
    "procurement": Permission.PROCUREMENT_READ,
    "quality": Permission.QUALITY_READ,
    "finance": Permission.INVOICE_VIEW,
    "bom": Permission.MANUFACTURING_READ,
    "bom_details": Permission.MANUFACTURING_READ,
    "bom_versions": Permission.MANUFACTURING_READ,
    "products": Permission.INVENTORY_READ,
    "deliveries": Permission.SALES_READ,
    "suppliers": Permission.PROCUREMENT_READ,
    "receipts": Permission.PROCUREMENT_READ,
    "rfqs": Permission.PROCUREMENT_READ,
    "material_requests": Permission.PROCUREMENT_READ,
    "supplier_invoices": Permission.SUPPLIER_INVOICE_VIEW,
    "dies": Permission.MANUFACTURING_READ,
    "reports": Permission.REPORTS_READ,
    "production_summary": Permission.MANUFACTURING_READ,
    "inventory_summary": Permission.INVENTORY_READ,
    "inventory_low_stock": Permission.INVENTORY_READ,
    "pending_sales_orders": Permission.SALES_READ,
    "overdue_invoices": Permission.INVOICE_VIEW,
    "procurement_summary": Permission.PROCUREMENT_READ,
    "quality_summary": Permission.QUALITY_READ,
    "finance_summary": Permission.REPORT_VIEW_FINANCIAL,
    "report_manufacturing_kpis": Permission.MANUFACTURING_READ,
    "report_output": Permission.MANUFACTURING_READ,
    "report_top_clients": Permission.SALES_READ,
    "report_finance_profit_loss": Permission.REPORT_VIEW_FINANCIAL,
    "report_finance_cash_flow": Permission.REPORT_VIEW_FINANCIAL,
    "planning": Permission.MANUFACTURING_READ,
    "create_sales": Permission.SALES_WRITE,
    "create_purchase": Permission.PROCUREMENT_WRITE,
    "create_work": Permission.MANUFACTURING_WRITE,
}
ACTION_PERMISSIONS.update({f"count_{scope}": ACTION_PERMISSIONS[scope] for scope in RECORDS})


async def assistant_repository(
    request: Request,
    tenant_id: Annotated[UUID, Depends(get_current_tenant_id)],
    user_id: Annotated[UUID, Depends(get_current_user_id)],
    role: Annotated[str, Depends(get_current_role)],
    payload: Annotated[dict, Depends(get_current_user_payload)],
) -> AsyncIterator[AssistantRepository]:
    if normalize_role_name(role) in {Role.CLIENT, Role.SUPPLIER} or payload.get("sid") or payload.get("cid"):
        raise HTTPException(403, "Assistant access denied")
    async with request.app.state.container.session_factory() as session:
        yield AssistantRepository(session, tenant_id, user_id)


Repository = Annotated[AssistantRepository, Depends(assistant_repository)]


async def available_actions(repo: Repository, role: Annotated[str, Depends(get_current_role)]) -> dict[str, Action]:
    permissions = await get_effective_role_permissions(repo.session, repo.tenant_id, role)
    actions = {
        action_id: action for action_id, action in REGISTRY.actions.items()
        if action_id in ACTION_PERMISSIONS and permissions.allows(ACTION_PERMISSIONS[action_id].value)
    }
    if normalize_role_name(role) in {Role.ADMIN, Role.TENANT_ADMIN}:
        actions["design_documents"] = REGISTRY.actions["design_documents"]
    if actions:
        actions["workflow_help"] = REGISTRY.actions["workflow_help"]
    if any(action.kind == "search" for action in actions.values()):
        return {"search": REGISTRY.actions["search"], **actions}
    return actions


Actions = Annotated[dict[str, Action], Depends(available_actions)]


@router.get("/voice", response_model=AssistantVoiceOptions)
async def voice_options(actions: Actions) -> AssistantVoiceOptions:
    models = await run_in_threadpool(voice_models) if actions else {}
    return AssistantVoiceOptions(languages=list(models))


@router.post("/voice/transcribe", response_model=AssistantTranscript)
@limiter.limit("12/minute")
async def transcribe_voice(
    request: Request, response: Response, actions: Actions, language: VoiceLanguage,
) -> AssistantTranscript:
    if not actions:
        raise HTTPException(403, "Assistant access denied")
    models = await run_in_threadpool(voice_models)
    if language not in models:
        raise HTTPException(503, "MedTrack voice transcription is unavailable for the selected language.")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "audio/pcm":
        raise HTTPException(415, "Expected a PCM voice recording.")

    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_PCM_BYTES:
            raise HTTPException(413, "Voice commands can be up to 12 seconds long.")
        audio.extend(chunk)
    if not audio or len(audio) % 2:
        raise HTTPException(422, "The microphone did not provide a valid recording.")

    try:
        transcript = await transcribe(models[language], bytes(audio))
    except VoiceUnavailableError as exc:
        raise HTTPException(503, "MedTrack could not load the speech model. Try again or type your command.") from exc
    response.headers["Cache-Control"] = "no-store"
    return AssistantTranscript(transcript=transcript)


def _missing_schema(exc: DBAPIError) -> bool:
    return getattr(exc.orig, "sqlstate", None) == "42P01"


async def _assistant_answer(result: dict, repo: AssistantRepository) -> dict:
    action_id = result.get("action", {}).get("id", "")
    if action_id == "inventory_low_stock":
        return {**result, **await _low_stock_answer(repo, result["query"])}
    if action_id == "pending_sales_orders":
        query = result["query"]
        start = end = None
        try:
            if query:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2}", query):
                    raise ValueError
                first, last = query.split("/")
                start, end = date.fromisoformat(first), date.fromisoformat(last)
                if start > end:
                    raise ValueError
        except ValueError:
            return {**result, "kind": "answer", "answer": (
                "Ask for pending orders with an optional order date range, for example from 2026-01-01 to 2026-01-31."
            )}
        total, numbers = await pending_sales_orders(repo.session, repo.tenant_id, start, end)
        lines = [f"Sales orders awaiting approval: {total:,}"]
        if start and end:
            lines.append(f"Order dates: {start} to {end}")
        if total > len(numbers):
            lines.append(f"Showing {len(numbers)} of {total} orders.")
        lines.extend(f"• {number}" for number in numbers)
        return {**result, "kind": "answer", "answer": "\n".join(lines)}
    scope = action_id.removeprefix("count_")
    if action_id.startswith("count_") and scope in RECORDS:
        count, _ = await assistant_records(repo.session, repo.tenant_id, scope)
        return {**result, "kind": "answer", "answer": f"Total {RECORDS[scope][2]}: {count:,} (excluding deleted records)."}
    if action_id != "sales_summary":
        return result
    answer = await catalog_sales_report(
        repo.session, repo.tenant_id, result["query"], result.get("period", "all"),
    )
    return {**result, "kind": "answer", "answer": answer}


async def _low_stock_answer(repo: AssistantRepository, query: str) -> dict:
    if query == "scope_needed":
        return {"kind": "answer", "query": "", "answer": (
            "I can show low-stock names and counts across this workspace. "
            'Use category "Name" or warehouse "Name or code". Stock is a current snapshot, so date filters are unavailable for this report.'
        )}
    if query == "end":
        return {"kind": "answer", "query": "end", "answer": (
            "There are no more low-stock items to show. Ask for low-stock items to refresh the list."
        )}
    start, separator, encoded = query.partition("|")
    offset = int(start) if re.fullmatch(r"[0-9]{1,7}", start) else 0
    filters: dict[str, str] = {}
    if separator:
        try:
            options = json.loads(encoded)
            if not isinstance(options, dict) or any(
                key not in {"category", "warehouse"} or not isinstance(value, str) or not 1 <= len(value) <= 100
                for key, value in options.items()
            ):
                raise ValueError("Invalid filters")
            filters = options
        except ValueError:
            return { "kind": "answer", "query": "end", "answer": "Please ask again with a quoted category or warehouse name." }
    total, rows = await ReportingService(repo.session).inventory_reorder_page(
        repo.tenant_id, limit=REPORT_PAGE_SIZE if query != "count" else 1, offset=offset,
        category=filters.get("category", ""), warehouse=filters.get("warehouse", ""),
    )
    lines = [f"Low-stock items: {total:,}", "Available stock is at or below the configured reorder level."]
    if "category" in filters:
        lines.append(f"Category: {filters['category']}")
    if "warehouse" in filters:
        lines.append(f"Assigned warehouse: {filters['warehouse']}. Quantities are material totals.")
    if query == "count" or total == 0:
        return {"kind": "answer", "query": "end", "answer": "\n".join(lines)}
    if not rows:
        lines.append("There are no items on this page. Ask for low-stock items to refresh the list.")
        return {"kind": "answer", "query": "end", "answer": "\n".join(lines)}
    end = offset + len(rows)
    if offset or end < total:
        lines.append(f"Showing {offset + 1:,}–{end:,} of {total:,} items.")
    for row in rows:
        available = f"{row['available']:,.4f}".rstrip("0").rstrip(".")
        reorder = f"{row['reorder_level']:,.4f}".rstrip("0").rstrip(".")
        unit = f" {row['uom']}" if row["uom"] else ""
        lines.append(f"• {row['name']} ({row['code']}) — Available {available}{unit} · Reorder level {reorder}{unit}")
    if end < total:
        lines.append("Say ‘show more’ for the next items.")
    return {"kind": "answer", "query": f"{offset}{separator}{encoded}" if end < total else "end", "answer": "\n".join(lines)}


async def _try_composable_query(
    body: AssistantCommandRequest,
    repo: AssistantRepository,
    role: str,
    started_at: float,
) -> dict | None:
    prev_spec: QuerySpec | None = None
    prev_record_id: str | None = None
    if body.structured_context and isinstance(body.structured_context.get("query_spec"), dict):
        try:
            prev_spec = QuerySpec.from_dict(body.structured_context["query_spec"])
            prev_record_id = body.structured_context.get("last_record_id")
        except Exception:
            prev_spec = None

    spec = parse_natural_query(body.text, previous_spec=prev_spec)
    if spec is None:
        return None

    # Keep simple legacy search/guide/navigate/unfiltered-count commands on their existing route
    if (
        not spec.is_followup
        and spec.operation in {OperationType.LIST, OperationType.SEARCH, OperationType.COUNT}
        and not spec.filters
        and not spec.date_range
        and not spec.metric
        and not spec.group_by
        and not spec.relationship
    ):
        legacy = parse_command(
            body.text,
            work_order_context=bool(body.current_work_order_id),
            catalog_context=body.catalog_context,
        )
        if legacy and legacy.action_id and legacy.action_id in ACTION_PERMISSIONS:
            # Only defer to legacy if it's NOT a "latest/oldest" query that legacy wrongly treated as search
            if legacy.query.lower() not in {"latest", "oldest", "newest", "recent"}:
                return None

    permissions = await get_effective_role_permissions(repo.session, repo.tenant_id, role)
    planned = plan_query(spec, permissions)
    is_admin = permissions.allows(Permission.RBAC_WRITE.value) or permissions.allows(Permission.AUDIT_READ.value)

    if not planned.authorized:
        dur = round((time.perf_counter() - started_at) * 1000, 2)
        diag = QueryDiagnosticEvent(
            timestamp=now_iso(),
            question=body.text,
            normalized_text=normalize(body.text),
            entity=spec.entity,
            operation=spec.operation.value,
            metric=spec.metric,
            filters=[{"field": f.field, "operator": f.operator.value, "value": f.value} for f in spec.filters],
            confidence=spec.confidence,
            clarification_reason=planned.rejection_reason,
            adapter="query_planner",
            duration_ms=dur,
            result_status="denied",
            error_class="PermissionDenied" if planned.missing_permission else "ValidationError",
        )
        DIAGNOSTICS.record(diag)
        if planned.missing_permission:
            return {"kind": "unavailable", "diagnostics": diag.to_dict() if is_admin else None}
        return {
            "kind": "answer",
            "answer": planned.rejection_reason or "That query combination is not supported.",
            "diagnostics": diag.to_dict() if is_admin else None,
        }

    exec_result = await execute_query_spec(
        repo.session, repo.tenant_id, planned, previous_record_id=prev_record_id,
    )
    payload = build_response_payload(spec, planned.meta, exec_result)
    dur = round((time.perf_counter() - started_at) * 1000, 2)
    status = "empty" if exec_result.total_count == 0 else "success"
    diag = QueryDiagnosticEvent(
        timestamp=now_iso(),
        question=body.text,
        normalized_text=normalize(body.text),
        entity=spec.entity,
        operation=spec.operation.value,
        metric=spec.metric,
        filters=[{"field": f.field, "operator": f.operator.value, "value": f.value} for f in spec.filters],
        confidence=spec.confidence,
        clarification_reason=None,
        adapter=exec_result.adapter_name,
        duration_ms=dur,
        result_status=status,
    )
    DIAGNOSTICS.record(diag)
    last_id = str(exec_result.rows[0]["id"]) if exec_result.rows and "id" in exec_result.rows[0] else None
    return {
        "kind": "answer",
        "answer": payload["answer"],
        "results": payload["results"],
        "navigation_href": payload["navigation_href"],
        "total_count": payload["total_count"],
        "query_spec": spec.to_dict(),
        "suggested_followups": payload.get("suggested_followups", []),
        "structured_context": {
            "query_spec": spec.to_dict(),
            "last_record_id": last_id,
        },
        "diagnostics": diag.to_dict() if is_admin else None,
    }


@router.post("/commands", response_model=AssistantResponse)
async def command(
    body: AssistantCommandRequest,
    repo: Repository,
    actions: Actions,
    role: Annotated[str, Depends(get_current_role)],
) -> dict:
    if not actions:
        return {"kind": "unavailable"}
    started_at = time.perf_counter()
    # Keep explicit legacy metric requests (inventory_low_stock pagination, pending_sales_orders, sales_summary)
    metric_req = parse_metric_request(body.text)
    if metric_req is None and body.previous_action not in {"inventory_low_stock", "sales_summary"}:
        composable = await _try_composable_query(body, repo, role, started_at)
        if composable is not None:
            return composable

    arguments = (
        body.text, body.previous_action, body.previous_query, body.awaiting_query,
        body.current_work_order_id, body.catalog_context, body.previous_bom_version,
    )
    try:
        result = await AssistantService(repo, repo.user_id, actions).resolve(*arguments)
        if result["kind"] == "clarify":
            await repo.session.commit()
    except DBAPIError as exc:
        if not _missing_schema(exc):
            raise
        await repo.session.rollback()
        result = await AssistantService(None, repo.user_id, actions).resolve(*arguments)
        result = {**result, "learning_available": False}
    final = await _assistant_answer(result, repo)
    dur = round((time.perf_counter() - started_at) * 1000, 2)
    DIAGNOSTICS.record(QueryDiagnosticEvent(
        timestamp=now_iso(),
        question=body.text,
        normalized_text=normalize(body.text),
        entity=final.get("action", {}).get("id") if final.get("action") else None,
        operation="LEGACY_ACTION",
        metric=None,
        filters=[],
        confidence=1.0 if final.get("kind") in {"answer", "action"} else 0.0,
        clarification_reason="Ambiguous or unrecognized" if final.get("kind") in {"clarify", "unrecognized"} else None,
        adapter="legacy_assistant_service",
        duration_ms=dur,
        result_status=final.get("kind", "unknown"),
    ))
    return final


@router.post("/clarifications/{clarification_id}", response_model=AssistantResponse)
async def confirm(clarification_id: UUID, body: AssistantClarificationRequest, repo: Repository, actions: Actions) -> dict:
    try:
        result = await AssistantService(repo, repo.user_id, actions).confirm(
            clarification_id, body.action_id, body.remember
        )
        if result["kind"] == "action":
            await repo.session.commit()
    except DBAPIError as exc:
        if not _missing_schema(exc):
            raise
        raise HTTPException(503, "Assistant storage is unavailable") from exc
    return await _assistant_answer(result, repo)


admin = APIRouter(prefix="/admin", dependencies=[Depends(require_permission(Permission.RBAC_WRITE.value))])


async def _ensure_storage(repo: Repository) -> None:
    try:
        await repo.list("model", scope=TENANT_SCOPE, limit=1)
    except DBAPIError as exc:
        if not _missing_schema(exc):
            raise
        raise HTTPException(503, "Assistant storage is unavailable") from exc


@admin.get("", response_model=AssistantAdminResponse)
async def administration(repo: Repository) -> dict:
    await _ensure_storage(repo)
    result: dict = {"actions": [asdict(action) for action in REGISTRY.actions.values()]}
    for kind, field in (("pattern", "patterns"), ("synonym", "synonyms"), ("article", "articles")):
        rows = await repo.list(kind, scope=TENANT_SCOPE, limit=500)
        value_key = "action_id" if kind == "pattern" else "value"
        result[field] = [{"phrase": row.key, "value": row.payload[value_key]} for row in rows]
    result["unrecognized"] = [
        {**row.payload, "id": row.key, "created_at": row.created_at}
        for row in await repo.list("clarification", scope=None, limit=100)
    ]
    result["models"] = [
        {
            "version": row.key,
            "algorithm": row.payload.get("algorithm", ALGORITHM),
            "sample_count": row.payload.get("sample_count", len(REGISTRY.examples) + len(row.payload.get("samples", []))),
        }
        for row in await repo.list("model", scope=TENANT_SCOPE)
    ]
    result["diagnostics_summary"] = DIAGNOSTICS.summary()
    result["recent_diagnostics"] = DIAGNOSTICS.recent(50)
    return result


@admin.put("/knowledge", status_code=204)
async def save_knowledge(body: KnowledgeRequest, repo: Repository) -> Response:
    await _ensure_storage(repo)
    phrase = normalize(body.phrase)
    if not phrase or len(phrase) > 320:
        raise HTTPException(422, "Enter a phrase containing letters or numbers")
    value = body.value.strip()
    if body.kind == "pattern":
        if value not in REGISTRY.actions:
            raise HTTPException(422, "Choose a registered action")
        if match_builtin(phrase):
            raise HTTPException(422, "This phrase already identifies a built-in action")
        payload = {"action_id": value}
    elif body.kind == "synonym":
        canonical = normalize(value)
        if not canonical or len(canonical) > 320 or canonical == phrase:
            raise HTTPException(422, "Enter a different canonical phrase")
        payload = {"value": canonical}
    else:
        payload = {"value": value}
    await repo.save(body.kind, TENANT_SCOPE, phrase, payload)
    await repo.session.commit()
    return Response(status_code=204)


def match_builtin(phrase: str) -> bool:
    return phrase in REGISTRY.examples


@admin.delete("/knowledge", status_code=204)
async def archive_knowledge(kind: str, phrase: str, repo: Repository) -> Response:
    await _ensure_storage(repo)
    if kind not in {"pattern", "synonym", "article"}:
        raise HTTPException(422, "Invalid knowledge type")
    row = await repo.find(kind, TENANT_SCOPE, normalize(phrase), lock=True)
    if row is None:
        raise HTTPException(404, "Knowledge entry not found")
    repo.archive(row)
    await repo.session.commit()
    return Response(status_code=204)


@admin.post("/unrecognized/{clarification_id}", status_code=204)
async def review(clarification_id: UUID, body: ReviewRequest, repo: Repository) -> Response:
    await _ensure_storage(repo)
    row = await repo.find_clarification_for_review(str(clarification_id))
    if row is None:
        raise HTTPException(404, "Command not found")
    payload = row.payload
    if payload["status"] in {"approved", "dismissed"}:
        raise HTTPException(409, "Command already reviewed")
    if body.action_id:
        if body.action_id not in REGISTRY.actions or match_builtin(payload["phrase"]):
            raise HTTPException(422, "Choose a registered action for a new phrase")
        await repo.save("pattern", TENANT_SCOPE, payload["phrase"], {"action_id": body.action_id})
    await repo.save(
        "clarification", row.scope, row.key,
        {**payload, "status": "dismissed" if body.dismiss else "approved", "action_id": body.action_id},
    )
    await repo.session.commit()
    return Response(status_code=204)


@admin.post("/models", response_model=AssistantModelResponse, status_code=201)
async def train(repo: Repository) -> dict:
    await _ensure_storage(repo)
    result = await AssistantService(repo, repo.user_id, REGISTRY.actions).train()
    await repo.session.commit()
    return result


router.include_router(admin)
