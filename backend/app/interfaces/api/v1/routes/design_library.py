"""Admin design library, independent of sales clients."""
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from backend.app.application.documents.services.design_library_service import DesignLibraryService
from backend.app.application.documents.services.document_storage_service import DocumentStorageService
from backend.app.interfaces.api.v1.dependencies.auth import get_container, get_current_tenant_id, get_current_user_id
from backend.app.interfaces.api.v1.routes.client_history import require_history_admin
from backend.app.interfaces.api.v1.schemas.design_library_schemas import LibraryMetadata, LibraryLink, LibraryPage, LibraryUploadResult, LibraryWorkOrder

router = APIRouter(prefix='/design-library', tags=['Design Library'], dependencies=[Depends(require_history_admin)])


@router.get('', response_model=LibraryPage)
async def search(request: Request, q: str = Query('', max_length=255), offset: int = Query(0, ge=0), tenant: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        return await DesignLibraryService(session).search(tenant, q, offset)


@router.get('/work-orders', response_model=list[LibraryWorkOrder])
async def work_orders(request: Request, q: str = Query('', max_length=255), tenant: UUID = Depends(get_current_tenant_id)):
    async with get_container(request).session_factory() as session:
        return await DesignLibraryService(session).work_orders(tenant, q)


@router.post('/files', response_model=LibraryUploadResult)
async def upload(request: Request, metadata: str = Form(...), file: UploadFile = File(...),
    tenant: UUID = Depends(get_current_tenant_id), actor: UUID = Depends(get_current_user_id)):
    try:
        details = LibraryMetadata.model_validate_json(metadata)
    except ValidationError as exc:
        raise HTTPException(422, 'Invalid document metadata') from exc
    async with get_container(request).session_factory() as session:
        try:
            return dict(duplicate=await DesignLibraryService(session, DocumentStorageService()).upload(tenant, actor, details, file))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except IntegrityError as exc:
            raise HTTPException(409, 'This document was uploaded concurrently. Retry to check for duplicates.') from exc
        except RuntimeError as exc:
            raise HTTPException(503, 'File storage is unavailable. Retry later.') from exc


@router.post('/revisions/{revision}/link', response_model=LibraryUploadResult)
async def link(revision: UUID, body: LibraryLink, request: Request,
    tenant: UUID = Depends(get_current_tenant_id), actor: UUID = Depends(get_current_user_id)):
    async with get_container(request).session_factory() as session:
        try:
            return dict(duplicate=await DesignLibraryService(session).link(tenant, actor, revision, body))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
