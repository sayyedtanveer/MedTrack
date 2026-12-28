"""Repeatable MedTrack load/plan benchmark. ONLY a newly-created local disposable DB.

Example:
  python -m scripts.performance.benchmark --database-url \
      postgresql+asyncpg://perf@127.0.0.1:55432/medtrack_perf_disposable
"""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import logging
import math
import os
import secrets
import tempfile
import time
from uuid import uuid4

from sqlalchemy.engine import make_url


def percentile(values: list[float], p: float) -> float:
    return round(sorted(values)[max(0, math.ceil(len(values) * p) - 1)], 2)


async def run(args, runtime: str):
    # Override .env before importing any application configuration.
    os.environ.update(
        DATABASE_URL=args.database_url, JWT_SECRET_KEY=secrets.token_hex(32),
        ENVIRONMENT="development", EMAIL_BACKEND="stub", RESEND_API_KEY="",
        UPLOAD_DIR=runtime + "/uploads", ERROR_LOG_SPOOL_PATH=runtime + "/spool.sqlite3",
        LOG_LEVEL="WARNING",
    )
    import httpx
    from sqlalchemy import insert, inspect, text
    from backend.app.main import app
    from backend.app.application.finance.finance_service import FinanceService
    from backend.app.infrastructure.persistence.database import Base
    from backend.app.infrastructure.persistence.models.tenant_model import TenantModel
    from backend.app.infrastructure.persistence.models.user_model import UserModel
    from backend.app.infrastructure.persistence.models.material_model import MaterialModel
    from backend.app.infrastructure.persistence.models.unit_of_measure_model import UnitOfMeasureModel
    from backend.app.infrastructure.persistence.models.item_template_model import ItemTemplateModel
    from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
    from backend.app.infrastructure.persistence.models.bom_model import BOMModel, BOMLineModel
    from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel, WorkOrderMaterialModel, WorkOrderLineModel
    from backend.app.infrastructure.persistence.models.material_shortage_model import MaterialShortageModel
    from backend.app.infrastructure.persistence.models.procurement_pricing_models import StandardCostRevisionModel
    from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel
    from backend.app.infrastructure.persistence.models.subcontract_model import SubcontractOrderModel
    from backend.app.infrastructure.persistence.models.sales_models import ClientModel, SalesOrderModel
    from backend.app.infrastructure.persistence.models.delivery_model import DeliveryOrderModel
    from backend.app.infrastructure.persistence.models.finance_models import InvoiceModel, JournalEntryModel, JournalLineModel, ChartOfAccountModel

    # Measure full ASGI middleware, serialization and live PostgreSQL I/O.
    # No external HTTP, email, production data or production credentials.
    async with app.router.lifespan_context(app):
        logging.getLogger().setLevel(logging.WARNING)
        logging.getLogger("performance_profiler").setLevel(logging.WARNING)
        container = app.state.container
        async with container.db_engine.begin() as conn:
            existing = await conn.run_sync(lambda sync: inspect(sync).get_table_names())
            if existing:
                raise RuntimeError("Refusing to seed: the disposable DB must be empty")
            await conn.run_sync(Base.metadata.create_all)

        today, now = date.today(), datetime.now(timezone.utc)
        credentials = []
        n = args.rows
        # Core bulk inserts avoid ORM setup cost in the seed itself.
        for tenant_number in range(2):
            tid, user, unit, template, variant, bom, client, supplier = [uuid4() for _ in range(8)]
            password = secrets.token_hex(16)
            email = f"synthetic-{tenant_number}@example.invalid"
            material_ids = [uuid4() for _ in range(n)]
            order_ids = [uuid4() for _ in range(n)]
            wo_ids = [uuid4() for _ in range(n)]
            async with container.db_engine.begin() as conn:
                async def add(model, rows):
                    await conn.execute(insert(model.__table__), rows)
                await add(TenantModel, [dict(id=tid, name="Synthetic", slug=f"perf-{tenant_number}", status="active")])
                await add(UserModel, [dict(id=user, tenant_id=tid, email=email, hashed_password=container.password_hasher.hash(password),
                                           first_name="Perf", last_name="User", role="admin")])
                await add(UnitOfMeasureModel, [dict(id=unit, tenant_id=tid, code="EA", name="Each", created_at=now, updated_at=now)])
                await add(ItemTemplateModel, [dict(id=template, tenant_id=tid, code="T", name="Template", base_unit_id=unit)])
                await add(ItemVariantModel, [dict(id=variant, tenant_id=tid, template_id=template, code="V", name="Variant", variant_key="V", base_unit_id=unit)])
                await add(MaterialModel, [dict(id=mid, tenant_id=tid, code=f"M-{i}", name=f"Material {i}", base_unit_id=unit,
                                               current_cost=5, current_stock=1, safety_stock=2)
                                          for i,mid in enumerate(material_ids)])
                await add(StandardCostRevisionModel, [dict(tenant_id=tid, material_id=mid, requested_by=user,
                    requested_cost=5,current_cost=5,reason="MANUAL_ADJUSTMENT",status="APPROVED",approved_by=user,approved_at=now)
                    for mid in material_ids[:10]])
                await add(BOMModel, [dict(id=bom, tenant_id=tid, variant_id=variant, version="1", is_active=True, valid_from=now, created_by=user)])
                await add(BOMLineModel, [dict(tenant_id=tid, bom_id=bom, material_id=material_ids[i % 10], unit_id=unit, quantity=1) for i in range(100)])
                await add(ClientModel, [dict(id=client, tenant_id=tid, code="C", name="Synthetic client")])
                await add(SupplierModel, [dict(id=supplier, tenant_id=tid, code="S", name="Synthetic supplier")])
                await add(SalesOrderModel, [dict(id=oid, tenant_id=tid, client_id=client, order_number=f"SO-{i}",
                                                order_date=today.isoformat(), delivery_date=today.isoformat(),
                                                status="SHIPPED", grand_total=100, expected_delivery_date=today)
                                           for i,oid in enumerate(order_ids)])
                await add(WorkOrderModel, [dict(id=wid, tenant_id=tid, wo_number=f"WO-{i}", product_id=variant, bom_id=bom,
                                                planned_quantity=10, status="MATERIAL_RESERVED", start_date=today, due_date=today,
                                                created_by=user, sales_order_id=order_ids[i])
                                            for i,wid in enumerate(wo_ids)])
                await add(WorkOrderMaterialModel, [dict(work_order_id=wid, material_id=material_ids[i], unit_id=unit,
                                                        required_quantity=10, issued_quantity=2)
                                                    for i,wid in enumerate(wo_ids)])
                await add(WorkOrderLineModel, [dict(tenant_id=tid, work_order_id=wo_ids[0], product_id=variant, bom_id=bom,
                                                   line_number=i+1, planned_quantity=10) for i in range(100)] +
                    [dict(tenant_id=tid, work_order_id=wid, product_id=variant, bom_id=bom,
                          line_number=1, planned_quantity=10) for wid in wo_ids[1:]])
                await add(MaterialShortageModel, [dict(tenant_id=tid, work_order_id=wid, material_id=material_ids[i],
                                                       required_quantity=10, available_quantity=1, shortage_quantity=9)
                                                  for i,wid in enumerate(wo_ids)])
                await add(DeliveryOrderModel, [dict(tenant_id=tid, sales_order_id=oid, delivery_number=f"DO-{i}", status="SHIPPED",
                                                      created_by=user, shipped_at=now) for i,oid in enumerate(order_ids)])
                await add(SubcontractOrderModel, [dict(tenant_id=tid, order_number=f"SC-{i}", supplier_id=supplier,
                                                        product_id=material_ids[i], product_type="material", quantity=10)
                                                   for i in range(n)])
                await add(InvoiceModel, [dict(tenant_id=tid, invoice_number=f"INV-{i}", client_id=client,
                                               client_name="Synthetic", grand_total=100, paid_amount=20,
                                               invoice_date=today-timedelta(days=i%180), due_date=today, status="PARTIAL")
                                          for i in range(n)])
            async with container.session_factory() as session:
                await FinanceService(session).ensure_finance_setup(tid)
                await session.commit()
            async with container.db_engine.begin() as conn:
                bank_id = (await conn.execute(text("SELECT id FROM chart_of_accounts WHERE tenant_id=:tid AND code='1000'"), {"tid":tid})).scalar_one()
                jrnl = [uuid4() for _ in range(n)]
                await add(JournalEntryModel, [dict(id=j, tenant_id=tid, entry_number=f"J-{i}", entry_date=today-timedelta(days=i%180),
                                                  reference_type="benchmark", reference_id=uuid4()) for i,j in enumerate(jrnl)])
                await add(JournalLineModel, [dict(journal_entry_id=j, account_id=bank_id, debit=20, credit=0) for j in jrnl])
            token = container.jwt_handler.create_access_token(str(user),str(tid),"admin")
            credentials.append((tid, token, bom, wo_ids[0], supplier))
        async with container.db_engine.begin() as conn:
            await conn.execute(text("ANALYZE"))
        tid, token, bom, wo, supplier = credentials[0]
        paths = {
            "inventory_shortages": "/api/v1/storekeeper/shortage-count",
            "manufacturing_detail": f"/api/v1/work-orders/{wo}",
            "manufacturing_report": "/api/v1/reports/production/summary",
            "procurement": f"/api/v1/subcontract/orders?limit=20&supplier_id={supplier}",
            "delivery": "/api/v1/delivery/dashboard",
            "bom_cost": f"/api/v1/boms/{bom}/cost",
            "finance": "/api/v1/finance/dashboard",
        }
        latencies: dict[str, list[float]] = defaultdict(list)
        errors: list[dict] = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,raise_app_exceptions=False),
                                     base_url="http://benchmark.local",headers={"Authorization":f"Bearer {token}"},trust_env=False,
                                     timeout=60) as api:
            # Warm up and execute MRP once (a write workload, not concurrent).
            start=time.perf_counter()
            response=await api.post("/api/v1/mrp/run")
            print(json.dumps({"mrp_run_ms":round((time.perf_counter()-start)*1000,2),"status":response.status_code,
                              "result":response.json() if response.status_code==200 else response.text[:160]}),flush=True)
            if response.status_code != 200:
                errors.append({"endpoint":"mrp_run","status":response.status_code})
            else:
                paths["mrp_list"]="/api/v1/mrp/suggestions/page?page=1&page_size=50"
            for name,path in paths.items():
                response=await api.get(path)
                print(f"warmup {name} HTTP {response.status_code}, {len(response.content)} bytes",flush=True)
                if response.status_code != 200:
                    print(response.text[:300],flush=True)
                    errors.append({"endpoint":name,"status":response.status_code})
            if errors:
                raise RuntimeError(f"Warmup failed: {errors}")
            # Compare legacy unbounded payloads with dashboard-sized reads.
            for name, paths_to_compare in {
                "inventory_shortages": ["/api/v1/storekeeper/shortage-queue", paths["inventory_shortages"]],
                "mrp_list": ["/api/v1/mrp/suggestions", paths["mrp_list"]],
            }.items():
                sizes = []
                for path in paths_to_compare:
                    response = await api.get(path)
                    sizes.append(len(response.content))
                print(json.dumps({"payload_comparison": name, "legacy_bytes": sizes[0], "optimized_bytes": sizes[1]}), flush=True)
            for concurrency in args.concurrency:
                latencies.clear()
                semaphore=asyncio.Semaphore(concurrency)
                async def hit(name,path):
                    async with semaphore:
                        start=time.perf_counter()
                        response=await api.get(path)
                        elapsed=(time.perf_counter()-start)*1000
                        latencies[name].append(elapsed)
                        if response.status_code!=200:
                            errors.append({"endpoint":name,"status":response.status_code})
                start=time.perf_counter()
                await asyncio.gather(*(hit(name,path) for _ in range(args.rounds) for name,path in paths.items()))
                total=sum(len(v) for v in latencies.values())
                print(json.dumps({"concurrency":concurrency,"requests":total,"rps":round(total/(time.perf_counter()-start),2),
                                  "error_count":len(errors),"results":{key:{
                                  "samples":len(v),"p50_ms":percentile(v,.5),"p95_ms":percentile(v,.95),
                                  "p99_ms":percentile(v,.99)} for key,v in latencies.items()}}),flush=True)

        # Read-only query plan review; plan candidates are experimental and
        # scoped to this newly-created synthetic database.
        statements = {
            "subcontract_page": f"SELECT id FROM subcontract_orders WHERE tenant_id='{tid}' AND supplier_id='{supplier}' AND NOT is_deleted ORDER BY created_at DESC,id LIMIT 20",
            "work_order_detail_lines": f"SELECT id FROM work_order_lines WHERE tenant_id='{tid}' AND work_order_id='{wo}' AND NOT is_deleted ORDER BY line_number,id",
            "finance_revenue": f"SELECT extract(year from invoice_date),extract(month from invoice_date),sum(grand_total) FROM invoices WHERE tenant_id='{tid}' AND NOT is_deleted AND invoice_date>=CURRENT_DATE-186 GROUP BY 1,2",
        }
        candidates = [
            "CREATE INDEX perf_subcontract_list ON subcontract_orders(tenant_id,supplier_id,created_at DESC,id) WHERE NOT is_deleted",
            "CREATE INDEX perf_work_order_line_list ON work_order_lines(tenant_id,work_order_id,line_number,id) WHERE NOT is_deleted",
            "CREATE INDEX perf_invoice_date ON invoices(tenant_id,invoice_date) WHERE NOT is_deleted",
        ]
        async with container.db_engine.begin() as conn:
            async def plans():
                return {name:(await conn.execute(text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+statement))).scalar_one()
                        for name,statement in statements.items()}
            before=await plans()
            for ddl in candidates:
                await conn.execute(text(ddl))
            await conn.execute(text("ANALYZE"))
            after=await plans()
            def summarize(plan):
                if isinstance(plan,str):
                    plan=json.loads(plan)
                root=plan[0]
                def nodes(p):
                    return [p["Node Type"] + (": "+p["Index Name"] if "Index Name" in p else "")]+[x for child in p.get("Plans",[]) for x in nodes(child)]
                return {"execution_ms":root["Execution Time"],"nodes":nodes(root["Plan"]),
                        "shared_hit_blocks":root["Plan"].get("Shared Hit Blocks",0)}
            print(json.dumps({"plans":{name:{"before":summarize(before[name]),"after":summarize(after[name])}
                                       for name in statements}}),flush=True)
        if errors:
            raise RuntimeError(f"Load test failures: {errors}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url",required=True)
    parser.add_argument("--rows",type=int,default=2000)
    parser.add_argument("--rounds",type=int,default=12)
    parser.add_argument("--concurrency",type=int,nargs="+",default=[1,10,25])
    args=parser.parse_args()
    url=make_url(args.database_url)
    if (url.drivername!="postgresql+asyncpg" or url.host not in {"127.0.0.1","localhost"} or
            not url.port or url.port==5432 or url.database!="medtrack_perf_disposable" or url.query):
        parser.error("Only a dedicated local medtrack_perf_disposable database on a non-default port is allowed")
    if args.rows<10 or args.rounds<1 or any(c<1 for c in args.concurrency):
        parser.error("Positive workload required (rows >=10)")
    with tempfile.TemporaryDirectory(prefix="medtrack-perf-") as runtime:
        asyncio.run(run(args,runtime))


if __name__=="__main__":
    main()
