"""Compatibility endpoint for clients using the first assistant query API."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.application.assistant.record_queries import assistant_records
from backend.app.interfaces.api.v1.routes.assistant import Actions, Repository

router = APIRouter(prefix="/assistant/query", tags=["Smart Assistant"])
ENTITY_SCOPES = {
    "bom": "bom", "work_order": "manufacturing", "material": "inventory",
    "sales_order": "sales", "purchase_order": "procurement",
}


class DynamicQueryRequest(BaseModel):
    intent: Literal["count", "list"]
    entity: str = Field(min_length=1, max_length=40)
    filters: dict[str, str] = Field(default_factory=dict)
    limit: int = Field(default=10, ge=1, le=100)


@router.post("")
async def execute_dynamic_query(body: DynamicQueryRequest, repo: Repository, actions: Actions) -> dict:
    scope = ENTITY_SCOPES.get(body.entity.lower().replace(" ", "_").removesuffix("s"))
    if not scope or body.filters:
        raise HTTPException(400, "Use the assistant command endpoint for filtered or unsupported queries.")
    if scope not in actions:
        raise HTTPException(403, "Assistant access denied")
    count, results = await assistant_records(
        repo.session, repo.tenant_id, scope, limit=body.limit if body.intent == "list" else 0,
    )
    return {"intent": body.intent, "entity": body.entity, "count": count, "results": results, "total_available": count}


@router.get("/health")
async def health_check() -> dict:
    return {"status": "healthy", "supported_entities": list(ENTITY_SCOPES), "supported_intents": ["count", "list"]}
