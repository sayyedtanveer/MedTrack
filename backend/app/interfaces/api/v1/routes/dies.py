"""Die master routes; mutations restricted to administrators."""
import asyncio
from uuid import UUID
from urllib.parse import quote
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError, ProgrammingError
from backend.app.interfaces.api.v1.dependencies.auth import get_container, get_current_tenant_id, get_current_user_id
from backend.app.interfaces.api.v1.dependencies.permissions import require_permission
from backend.app.interfaces.api.v1.routes.client_history import require_history_admin
from backend.app.interfaces.api.v1.schemas.die_schemas import DieCreate, DiePage, DieResponse, WorkOrderDieResponse
from backend.app.application.manufacturing.services.die_service import DieService
from backend.app.application.documents.services.document_storage_service import DocumentStorageService
router = APIRouter(prefix='/dies', tags=['Die Master'])


@router.get('', response_model=DiePage, dependencies=[Depends(require_permission('manufacturing:read'))])
async def search(request: Request, q: str = Query('', max_length=255), offset: int = Query(0, ge=0), tenant: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        try:
            rows, total = await DieService(session).search(tenant, q, offset)
        except ProgrammingError as exc:
            if getattr(exc.orig, 'sqlstate', None) == '42P01':
                raise HTTPException(503, 'Die Master database setup is pending. Ask your administrator to complete setup.') from exc
            raise
        return dict(total=total, items=[DieResponse.model_validate(row).model_copy(update={'has_image': bool(row.image_path)}) for row in rows])


@router.post('', response_model=DieResponse, status_code=201, dependencies=[Depends(require_history_admin)])
async def create(request: Request, metadata: str = Form(...), file: UploadFile | None = File(None),
    tenant: UUID = Depends(get_current_tenant_id), actor: UUID = Depends(get_current_user_id)):
    try:
        data = DieCreate.model_validate_json(metadata)
    except ValidationError as exc:
        raise HTTPException(422, 'Invalid die details. Check code, description and numeric fields.') from exc
    async with get_container(request).session_factory() as session:
        try:
            row = await DieService(session, DocumentStorageService()).create(tenant, actor, data.model_dump(), file)
            return DieResponse.model_validate(row).model_copy(update={'has_image': bool(row.image_path)})
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except IntegrityError as exc:
            raise HTTPException(409, 'Die code already exists') from exc
        except RuntimeError as exc:
            raise HTTPException(503, 'File storage is unavailable. Retry later.') from exc


@router.get('/work-orders/{work_order}', response_model=list[WorkOrderDieResponse], dependencies=[Depends(require_permission('manufacturing:read'))])
async def linked(work_order: UUID, request: Request, tenant: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        try:
            return await DieService(session).for_work_order(tenant, work_order)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ProgrammingError as exc:
            if getattr(exc.orig, 'sqlstate', None) == '42P01':
                raise HTTPException(503, 'Die Master database setup is pending. Ask your administrator to complete setup.') from exc
            raise


@router.get('/{die_id}/image', dependencies=[Depends(require_permission('manufacturing:read'))])
async def image(die_id: UUID, request: Request, tenant: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        try:
            row = await DieService(session).get(tenant, die_id)
            if not row.image_path:
                raise ValueError('No photo/chart recorded')
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        try:
            content = await asyncio.to_thread(DocumentStorageService().load_pdf, row.image_path)
        except (RuntimeError, FileNotFoundError) as exc:
            raise HTTPException(503, 'Photo/chart could not be retrieved') from exc
        return Response(content, media_type=row.image_type, headers={'Content-Disposition': f"attachment; filename*=UTF-8''{quote(row.image_name)}", 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
