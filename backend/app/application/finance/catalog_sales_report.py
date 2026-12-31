"""Booked sales grouped by the tenant's own product catalog."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from difflib import SequenceMatcher
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from backend.app.domain.assistant.intent import normalize
from backend.app.domain.assistant.language import SalesPeriod
from backend.app.domain.sales.value_objects.order_status import OrderStatus
from backend.app.infrastructure.persistence.models.item_template_model import ItemTemplateModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.material_category_model import MaterialCategoryModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.sales_models import SalesOrderLineModel, SalesOrderModel
from backend.app.infrastructure.persistence.models.tenant_model import TenantModel


BOOKED = tuple(status.value for status in OrderStatus if status not in {
    OrderStatus.DRAFT, OrderStatus.PENDING_APPROVAL, OrderStatus.REJECTED, OrderStatus.CANCELLED,
})


@dataclass(frozen=True)
class CatalogItem:
    kind: str
    id: UUID
    name: str
    code: str


async def _catalog_items(session: AsyncSession, tenant_id: UUID, query: str) -> list[CatalogItem]:
    kinds = (
        ("category", MaterialCategoryModel, MaterialCategoryModel.code_prefix),
        ("product", ItemTemplateModel, ItemTemplateModel.code),
        ("variant", ItemVariantModel, ItemVariantModel.code),
        ("finished good", MaterialModel, MaterialModel.code),
    )
    items: list[CatalogItem] = []
    prefix = normalize(query).split()[0][:3]
    for kind, model, code in kinds:
        exact = or_(func.lower(model.name) == query.lower(), func.lower(code) == query.lower())
        match = or_(exact, model.name.icontains(query, autoescape=True))
        if len(prefix) == 3 and len(normalize(query)) >= 5:
            match = or_(match, model.name.istartswith(prefix, autoescape=True))
        statement = select(model.id, model.name, code).where(
            model.tenant_id == tenant_id, model.is_deleted.is_(False), match,
        )
        if model is MaterialModel:
            statement = statement.where(MaterialModel.material_type == "finished")
        rows = (await session.execute(statement.order_by(case((exact, 0), else_=1), model.name).limit(60))).all()
        items.extend(CatalogItem(kind, row[0], row[1], row[2]) for row in rows)
    return items


def _match_score(query: str, item: CatalogItem) -> float:
    if query == normalize(item.code):
        return 1.1
    name = normalize(item.name)
    if query == name:
        return {"category": 1.05, "product": 1.04, "variant": 1.03, "finished good": 1.02}[item.kind]
    if f" {query} " in f" {name} ":
        return 0.9
    return SequenceMatcher(None, query, name, autojunk=False).ratio() if min(len(name), len(query)) >= 5 else 0.0


def _line_filter(tenant_id: UUID, item: CatalogItem) -> ColumnElement[bool]:
    line = SalesOrderLineModel
    variant = ItemVariantModel
    template = ItemTemplateModel
    material = MaterialModel
    variants = select(variant.id).where(variant.tenant_id == tenant_id, variant.is_deleted.is_(False))
    if item.kind == "variant":
        return and_(line.product_type == "variant", line.product_id == item.id)
    if item.kind == "product":
        return and_(line.product_type == "variant", line.product_id.in_(variants.where(variant.template_id == item.id)))
    if item.kind == "finished good":
        return or_(
            and_(line.product_type == "finished_product", line.product_id == item.id),
            and_(line.product_type == "variant", line.product_id.in_(variants.where(variant.material_id == item.id))),
        )
    variants = (
        variants.join(template, and_(
            template.id == variant.template_id, template.tenant_id == tenant_id, template.is_deleted.is_(False),
        ))
        .outerjoin(material, and_(
            material.id == variant.material_id, material.tenant_id == tenant_id, material.is_deleted.is_(False),
        ))
        .where(func.coalesce(template.category_id, material.category_id) == item.id)
    )
    finished = select(material.id).where(
        material.tenant_id == tenant_id, material.is_deleted.is_(False),
        material.material_type == "finished", material.category_id == item.id,
    )
    return or_(
        and_(line.product_type == "variant", line.product_id.in_(variants)),
        and_(line.product_type == "finished_product", line.product_id.in_(finished)),
    )


def _date_bounds(period: SalesPeriod, tenant_timezone: str | None) -> tuple[date | None, date | None]:
    if period == "all":
        return None, None
    zone = timezone.utc
    if tenant_timezone:
        try:
            zone = ZoneInfo(tenant_timezone)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    today = datetime.now(zone).date()
    month_start = today.replace(day=1)
    if period == "today":
        return today, today + timedelta(days=1)
    if period == "last_month":
        return (month_start - timedelta(days=1)).replace(day=1), month_start
    if period == "this_year":
        return today.replace(month=1, day=1), today + timedelta(days=1)
    return month_start, today + timedelta(days=1)


async def catalog_sales_report(
    session: AsyncSession, tenant_id: UUID, query: str, period: SalesPeriod,
) -> str:
    tenant = (await session.execute(select(
        TenantModel.name, TenantModel.company_name, TenantModel.currency_code, TenantModel.timezone,
    ).where(TenantModel.id == tenant_id, TenantModel.is_deleted.is_(False)))).one_or_none()
    if tenant is None:
        return "Sales reporting is unavailable for this workspace."

    order = SalesOrderModel
    line = SalesOrderLineModel
    filters = [
        order.tenant_id == tenant_id, order.is_deleted.is_(False), order.status.in_(BOOKED),
        func.coalesce(line.line_status, "") != "CANCELLED", line.status != "CANCELLED",
    ]
    label = "all products"
    query = query.strip()
    normalized = normalize(query)
    if normalized and normalized not in {normalize(tenant.name), normalize(tenant.company_name or "")}:
        catalog = await _catalog_items(session, tenant_id, query)
        scored = sorted(
            ((item, _match_score(normalized, item)) for item in catalog), key=lambda match: -match[1],
        )
        if not scored or scored[0][1] < 0.83:
            return f'I couldn’t match “{query}” to this workspace’s catalog. Try a category, product name, or SKU.'
        match, confidence = scored[0]
        if confidence < 1:
            suggestions = list(dict.fromkeys(
                item.name for item, score in scored if score >= max(0.83, confidence - 0.04)
            ))[:4]
            names = ", ".join(f'“{name}”' for name in suggestions)
            return f'Did you mean {names}?\nAsk again with an exact catalog name or SKU to see the sales total.'
        alternatives = [item for item, score in scored if score == confidence]
        if len(alternatives) > 1:
            names = ", ".join(f"{item.name} ({item.kind}, {item.code})" for item in alternatives[:4])
            return f"I found several catalog matches: {names}. Which product, category, or SKU did you mean?"
        label = f"{match.name} ({match.kind})"
        filters.append(_line_filter(tenant_id, match))

    start, end = _date_bounds(period, tenant.timezone)
    date_label = "All recorded dates"
    if start and end:
        filters.extend((order.order_date >= start.isoformat(), order.order_date < end.isoformat()))
        date_label = f"{start:%d %b %Y} to {end - timedelta(days=1):%d %b %Y}"
    amount, orders = (await session.execute(
        select(func.coalesce(func.sum(line.line_total - line.tax_amount), 0), func.count(order.id.distinct()))
        .select_from(line)
        .join(order, order.id == line.sales_order_id)
        .where(*filters)
    )).one()
    currency = f" {tenant.currency_code}" if tenant.currency_code else ""
    return (
        f"Booked sales for {label}: {Decimal(amount):,.2f}{currency} across {orders} "
        f"{'order' if orders == 1 else 'orders'}.\n"
        f"{date_label}. Line value before tax and order-level discounts."
    )
