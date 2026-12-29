"""
Dynamic Query Endpoint for AI Assistant
Handles database queries based on natural language
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.infrastructure.persistence.models.bom_model import BOMModel
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.sales_models import SalesOrderModel
from backend.app.infrastructure.persistence.models.purchase_order_model import PurchaseOrderModel
from backend.app.interfaces.api.v1.dependencies.auth import get_current_tenant_id

router = APIRouter(prefix="/assistant/query", tags=["Smart Assistant - Dynamic Queries"])


async def _get_db_session(request: Request):
    """Get database session from container"""
    factory = request.app.state.container.session_factory
    async with factory() as session:
        yield session


class DynamicQueryRequest(BaseModel):
    """Request for dynamic database query"""
    intent: str = Field(..., description="Query intent: count, list, search, status, etc.")
    entity: str = Field(..., description="Entity type: bom, work_order, material, etc.")
    filters: dict = Field(default_factory=dict, description="Optional filters")
    limit: int = Field(default=100, le=1000, description="Result limit")


class DynamicQueryResponse(BaseModel):
    """Response with query results"""
    intent: str
    entity: str
    count: int | None = None
    results: list[dict] = []
    total_available: int | None = None


# Entity mapping to SQLAlchemy models
ENTITY_MODELS = {
    "bom": BOMModel,
    "boms": BOMModel,
    "work_order": WorkOrderModel,
    "work_orders": WorkOrderModel,
    "material": MaterialModel,
    "materials": MaterialModel,
    "sales_order": SalesOrderModel,
    "sales_orders": SalesOrderModel,
    "purchase_order": PurchaseOrderModel,
    "purchase_orders": PurchaseOrderModel,
}


@router.post("", response_model=DynamicQueryResponse)
async def execute_dynamic_query(
    request: DynamicQueryRequest,
    tenant_id: Annotated[UUID, Depends(get_current_tenant_id)],
    session: Annotated[AsyncSession, Depends(_get_db_session)],
) -> DynamicQueryResponse:
    """
    Execute dynamic database query based on AI Assistant intent
    
    Examples:
    - intent="count", entity="bom" → Returns total BOMs
    - intent="list", entity="work_order" → Returns work orders list
    - intent="search", entity="sales_order", filters={"code": "SO-123"}
    """
    
    # Get model for entity
    entity_normalized = request.entity.lower().replace(" ", "_")
    model = ENTITY_MODELS.get(entity_normalized)
    
    if not model:
        raise HTTPException(
            400, 
            f"Unknown entity: {request.entity}. "
            f"Supported: {', '.join(ENTITY_MODELS.keys())}"
        )
    
    # Build base query with tenant isolation
    base_conditions = [
        model.tenant_id == tenant_id,
        model.is_deleted == False,  # noqa: E712
    ]
    
    # Apply additional filters
    for key, value in request.filters.items():
        if hasattr(model, key):
            base_conditions.append(getattr(model, key) == value)
    
    try:
        # Handle different intents
        if request.intent == "count":
            # Count query
            stmt = select(func.count()).select_from(model).where(*base_conditions)
            result = await session.execute(stmt)
            count = result.scalar_one()
            
            return DynamicQueryResponse(
                intent=request.intent,
                entity=request.entity,
                count=count,
                total_available=count,
            )
        
        elif request.intent in ("list", "search", "status"):
            # List/Search query
            stmt = (
                select(model)
                .where(*base_conditions)
                .order_by(model.created_at.desc())
                .limit(request.limit)
            )
            
            result = await session.execute(stmt)
            records = result.scalars().all()
            
            # Count total available
            count_stmt = select(func.count()).select_from(model).where(*base_conditions)
            count_result = await session.execute(count_stmt)
            total_count = count_result.scalar_one()
            
            # Convert to dict
            results = []
            for record in records:
                record_dict = {}
                for column in model.__table__.columns:
                    value = getattr(record, column.name)
                    # Convert UUID and datetime to string
                    if value is not None:
                        if hasattr(value, 'isoformat'):
                            value = value.isoformat()
                        elif hasattr(value, '__str__') and 'UUID' in str(type(value)):
                            value = str(value)
                    record_dict[column.name] = value
                results.append(record_dict)
            
            return DynamicQueryResponse(
                intent=request.intent,
                entity=request.entity,
                count=len(results),
                results=results,
                total_available=total_count,
            )
        
        elif request.intent == "aggregate":
            # Aggregation query (sum, avg, min, max)
            agg_field = request.filters.get("field", "id")
            agg_type = request.filters.get("type", "count")
            
            if not hasattr(model, agg_field):
                raise HTTPException(400, f"Unknown field: {agg_field}")
            
            if agg_type == "sum":
                stmt = select(func.sum(getattr(model, agg_field))).where(*base_conditions)
            elif agg_type == "avg":
                stmt = select(func.avg(getattr(model, agg_field))).where(*base_conditions)
            elif agg_type == "min":
                stmt = select(func.min(getattr(model, agg_field))).where(*base_conditions)
            elif agg_type == "max":
                stmt = select(func.max(getattr(model, agg_field))).where(*base_conditions)
            else:
                stmt = select(func.count()).select_from(model).where(*base_conditions)
            
            result = await session.execute(stmt)
            value = result.scalar_one()
            
            return DynamicQueryResponse(
                intent=request.intent,
                entity=request.entity,
                count=1,
                results=[{f"{agg_type}_{agg_field}": value}],
            )
        
        else:
            raise HTTPException(400, f"Unsupported intent: {request.intent}")
    
    except Exception as e:
        raise HTTPException(500, f"Query execution failed: {str(e)}")


@router.get("/health")
async def health_check() -> dict:
    """Health check for dynamic query endpoint"""
    return {
        "status": "healthy",
        "supported_entities": list(ENTITY_MODELS.keys()),
        "supported_intents": ["count", "list", "search", "status", "aggregate"],
    }
