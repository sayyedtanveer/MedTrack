"""Admin-only client history and historical design archive."""
import asyncio
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError

from backend.app.application.documents.services.document_storage_service import DocumentStorageService
from backend.app.application.sales.services.client_history_service import ArchiveMetadata, ClientHistoryService
from backend.app.interfaces.api.v1.dependencies.auth import get_container, get_current_role, get_current_tenant_id, get_current_user_id
from backend.app.interfaces.api.v1.schemas.client_history_schemas import (
    ClientHistoryResponse, ClientHistorySearchItem, HistoryFileMetadata, HistoryUploadResult, ReuseHistoryFileRequest,
)


async def require_history_admin(role: str = Depends(get_current_role)) -> None:
    value = getattr(role, 'value', role)
    if str(value).lower() not in ('admin', 'tenant_admin'):
        raise HTTPException(status_code=403, detail='Client history is available to administrators only')


router = APIRouter(prefix='/sales/client-history', tags=['Client History'], dependencies=[Depends(require_history_admin)])


@router.get('/clients', response_model=list[ClientHistorySearchItem])
async def search_clients(request: Request, q: str = Query('', max_length=255),
                         offset: int = Query(0, ge=0), tenant_id: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        return await ClientHistoryService(session).search(tenant_id, q, offset)


@router.get('/clients/{client_id}', response_model=ClientHistoryResponse)
async def get_client_history(client_id: UUID, request: Request,
    orders_offset: int = Query(0, ge=0), archive_offset: int = Query(0, ge=0),
    invoice_offset: int = Query(0, ge=0), q: str = Query('', max_length=255),
    tenant_id: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        try:
            return await ClientHistoryService(session).history(tenant_id, client_id,
                orders_offset, archive_offset, invoice_offset, q)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post('/clients/{client_id}/files', response_model=HistoryUploadResult)
async def upload_history_file(client_id: UUID, request: Request, file: UploadFile = File(...),
    metadata: str = Form(...), tenant_id: UUID = Depends(get_current_tenant_id),
    actor: UUID = Depends(get_current_user_id)):
    try:
        details = HistoryFileMetadata.model_validate_json(metadata)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail='Invalid file metadata') from exc
    async with get_container(request).session_factory() as session:
        try:
            service = ClientHistoryService(session, DocumentStorageService())
            row, duplicate = await service.upload(tenant_id, client_id, actor,
                ArchiveMetadata(**details.model_dump()), file)
            return dict(item=service.archive_item(row), duplicate=duplicate)
        except ValueError as exc:
            await session.rollback()
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail='File storage is unavailable. Retry this upload later.') from exc


@router.get('/files/{file_id}/download')
async def download_history_file(file_id: UUID, request: Request,
    tenant_id: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        try:
            row = await ClientHistoryService(session).file(tenant_id, file_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            content = await asyncio.to_thread(DocumentStorageService().load_pdf, row.storage_path)
        except (RuntimeError, FileNotFoundError) as exc:
            raise HTTPException(status_code=503, detail='File could not be retrieved. Try again later.') from exc
        return Response(content, media_type=row.content_type, headers={
            'Content-Disposition': f"attachment; filename*=UTF-8''{quote(row.file_name)}",
            'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store',
        })


@router.post('/files/{file_id}/reuse', response_model=HistoryUploadResult)
async def reuse_history_file(file_id: UUID, body: ReuseHistoryFileRequest, request: Request,
    tenant_id: UUID = Depends(get_current_tenant_id), actor: UUID = Depends(get_current_user_id)):
    async with get_container(request).session_factory() as session:
        try:
            service = ClientHistoryService(session)
            row, duplicate = await service.reuse(tenant_id, file_id, body.client_id, actor,
                ArchiveMetadata(**body.metadata.model_dump()))
            return dict(item=service.archive_item(row), duplicate=duplicate)
        except ValueError as exc:
            await session.rollback()
            raise HTTPException(status_code=400, detail=str(exc)) from exc
