"""Composable dynamic query endpoint for MedTrack Smart Assistant."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.application.assistant.query_executor import execute_query_spec
from backend.app.application.assistant.query_planner import plan_query
from backend.app.application.assistant.response_builder import build_response_payload
from backend.app.application.rbac.service import get_effective_role_permissions
from backend.app.domain.assistant.entity_catalog import ENTITY_CATALOG
from backend.app.domain.assistant.query_spec import FilterOperator, OperationType, QueryFilter, QuerySpec
from backend.app.interfaces.api.v1.dependencies.auth import get_current_role
from backend.app.interfaces.api.v1.routes.assistant import Actions, Repository

router = APIRouter(prefix="/assistant/query", tags=["Smart Assistant"])


class DynamicQueryRequest(BaseModel):
    intent: str = Field(default="list", min_length=1, max_length=32)
    entity: str = Field(min_length=1, max_length=60)
    filters: dict[str, Any] = Field(default_factory=dict)
    limit: int = Field(default=10, ge=1, le=50)


@router.post("")
async def execute_dynamic_query(
    body: DynamicQueryRequest,
    repo: Repository,
    actions: Actions,
    role: Annotated[str, Depends(get_current_role)],
) -> dict:
    if not actions:
        raise HTTPException(403, "Assistant access denied")
    entity_key = body.entity.upper().replace(" ", "_")
    alias_map = {
        "MATERIAL": "RAW_MATERIAL",
        "MATERIALS": "RAW_MATERIAL",
        "WORK_ORDERS": "WORK_ORDER",
        "SALES_ORDERS": "SALES_ORDER",
        "PURCHASE_ORDERS": "PURCHASE_ORDER",
        "BOMS": "BOM",
        "CUSTOMERS": "CUSTOMER",
        "SUPPLIERS": "SUPPLIER",
        "INVOICES": "INVOICE",
    }
    entity_id = alias_map.get(entity_key, entity_key)
    if entity_id not in ENTITY_CATALOG:
        raise HTTPException(400, f"Unsupported entity: {body.entity}")
    try:
        op = OperationType(body.intent.upper())
    except ValueError:
        raise HTTPException(400, f"Unsupported operation: {body.intent}")

    filters = [
        QueryFilter(field=k, operator=FilterOperator.EQ, value=v)
        for k, v in body.filters.items()
    ]
    spec = QuerySpec(entity=entity_id, operation=op, filters=filters, limit=body.limit)
    permissions = await get_effective_role_permissions(repo.session, repo.tenant_id, role)
    planned = plan_query(spec, permissions)
    if not planned.authorized:
        status_code = 403 if planned.missing_permission else 400
        raise HTTPException(status_code, planned.rejection_reason)

    res = await execute_query_spec(repo.session, repo.tenant_id, planned)
    payload = build_response_payload(spec, planned.meta, res)
    compat_results = [
        {**r, "name": r["label"]}
        for r in payload["results"]
    ]
    return {
        "intent": op.value.lower(),
        "entity": entity_id,
        "count": res.total_count,
        "results": compat_results,
        "total_available": res.total_count,
        "answer": payload["answer"],
    }


@router.get("/health")
async def health_check() -> dict:
    return {
        "status": "healthy",
        "supported_entities": list(ENTITY_CATALOG.keys()),
        "supported_intents": [op.value.lower() for op in OperationType],
    }
