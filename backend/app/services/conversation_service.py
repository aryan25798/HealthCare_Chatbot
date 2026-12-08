"""Patient-isolated multi-turn conversation memory manager."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.conversation import ConversationMessage


class ConversationManager:
    """Persists and retrieves conversation turns scoped strictly to one patient_id."""

    def __init__(self, db: Session, max_history: int = 20) -> None:
        self.db = db
        self.max_history = max_history

    def append_message(self, patient_id: str, role: str, content: str) -> ConversationMessage:
        """Store a single user or assistant turn for the given patient_id."""
        row = ConversationMessage(
            patient_id=patient_id,
            role=role,
            content=content,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def get_history(self, patient_id: str) -> list[dict[str, str]]:
        """Return ordered recent conversation history for the given patient_id."""
        stmt = (
            select(ConversationMessage)
            .where(ConversationMessage.patient_id == patient_id)
            .order_by(ConversationMessage.id.desc())
            .limit(self.max_history)
        )
        rows = list(self.db.execute(stmt).scalars().all())
        rows.reverse()
        return [{"role": row.role, "content": row.content} for row in rows]

    def clear_history(self, patient_id: str) -> int:
        """Delete all conversation turns for the given patient_id."""
        result = self.db.execute(
            delete(ConversationMessage).where(ConversationMessage.patient_id == patient_id)
        )
        self.db.commit()
        return int(result.rowcount or 0)
