from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.infrastructure.persistence.models.assistant_models import AssistantRecordModel


class AssistantRepository:
    def __init__(self, session: AsyncSession, tenant_id: UUID, user_id: UUID) -> None:
        self.session = session
        self.tenant_id = tenant_id
        self.user_id = user_id

    def _active(self, kind: str) -> Select[tuple[AssistantRecordModel]]:
        return select(AssistantRecordModel).where(
            AssistantRecordModel.tenant_id == self.tenant_id,
            AssistantRecordModel.kind == kind,
            AssistantRecordModel.is_deleted.is_(False),
        )

    async def find(self, kind: str, scope: str, key: str, *, lock: bool = False) -> AssistantRecordModel | None:
        stmt = self._active(kind).where(AssistantRecordModel.scope == scope, AssistantRecordModel.key == key)
        if lock:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def list(self, kind: str, *, scope: str | None, limit: int = 100) -> list[AssistantRecordModel]:
        active = self._active(kind)
        if scope is not None:
            active = active.where(AssistantRecordModel.scope == scope)
        stmt = (
            active
            .order_by(AssistantRecordModel.created_at.desc(), AssistantRecordModel.id.desc())
            .limit(limit)
        )
        return list(await self.session.scalars(stmt))

    async def find_clarification_for_review(self, key: str) -> AssistantRecordModel | None:
        stmt = self._active("clarification").where(AssistantRecordModel.key == key).with_for_update()
        return await self.session.scalar(stmt)

    async def save(self, kind: str, scope: str, key: str, payload: dict, *, overwrite: bool = True) -> bool:
        now = datetime.now(timezone.utc)
        stmt = insert(AssistantRecordModel).values(
            tenant_id=self.tenant_id,
            kind=kind,
            scope=scope,
            key=key,
            payload=payload,
            created_by=self.user_id,
            created_at=now,
            updated_by=self.user_id,
            updated_at=now,
        )
        if overwrite:
            stmt = stmt.on_conflict_do_update(
                index_elements=["tenant_id", "kind", "scope", "key"],
                set_={
                    "payload": stmt.excluded.payload,
                    "is_deleted": False,
                    "deleted_at": None,
                    "updated_by": self.user_id,
                    "updated_at": now,
                },
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=["tenant_id", "kind", "scope", "key"])
        return (await self.session.scalar(stmt.returning(AssistantRecordModel.id))) is not None

    def archive(self, record: AssistantRecordModel) -> None:
        now = datetime.now(timezone.utc)
        record.is_deleted = True
        record.deleted_at = now
        record.updated_at = now
        record.updated_by = self.user_id
