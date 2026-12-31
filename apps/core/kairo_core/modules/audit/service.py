from datetime import UTC, datetime, timedelta

from opentelemetry import trace
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.modules.audit.models import Action, AuditEntry

_MAX_DETAIL_LENGTH = 200


class AuditService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def record(
        self,
        action: Action,
        actor_id: int | None,
        *,
        target_id: int | None = None,
        detail: str | None = None,
    ) -> None:
        """Note an action. The caller's commit saves it together with the action itself."""
        context = trace.get_current_span().get_span_context()
        self._db.add(
            AuditEntry(
                action=action.value,
                actor_id=actor_id,
                target_id=target_id,
                detail=detail[:_MAX_DETAIL_LENGTH] if detail else None,
                trace_id=trace.format_trace_id(context.trace_id) if context.is_valid else None,
            )
        )

    async def list_entries(
        self, user_id: int | None, before_id: int | None, limit: int
    ) -> list[AuditEntry]:
        """Return the newest entries first; with a user, what they did and what was done to them."""
        query = select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)
        if user_id is not None:
            query = query.where(
                or_(AuditEntry.actor_id == user_id, AuditEntry.target_id == user_id)
            )
        if before_id is not None:
            query = query.where(AuditEntry.id < before_id)
        return list(await self._db.scalars(query))

    async def count_since(self, action: Action, since: datetime) -> int:
        query = select(func.count()).where(
            AuditEntry.action == action.value, AuditEntry.created_at >= since
        )
        return await self._db.scalar(query) or 0

    async def delete_old(self, keep_days: int) -> None:
        cutoff = datetime.now(UTC) - timedelta(days=keep_days)
        await self._db.execute(delete(AuditEntry).where(AuditEntry.created_at < cutoff))
        await self._db.commit()
