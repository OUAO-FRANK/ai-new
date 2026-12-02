"""Read-only admin inbox and support metrics."""

import json

from sqlalchemy import select, text

from backend import database
from backend.models import Ticket


_ANSWER_ROWS = """
    FROM messages m
    JOIN conversations c ON c.id = m.conversation_id
    LEFT JOIN answer_ratings r ON r.message_id = m.id
    WHERE c.user_id <> 'anonymous' AND c.user_id <> '' AND m.role = 'assistant'
"""
_RATING_ROWS = """
    FROM answer_ratings r
    JOIN messages m ON m.id = r.message_id
    JOIN conversations c ON c.id = m.conversation_id
    LEFT JOIN answer_context a ON a.message_id = m.id
    LEFT JOIN messages question ON question.id = a.question_message_id
    WHERE c.user_id <> 'anonymous' AND c.user_id <> '' AND m.role = 'assistant'
"""


def _metrics(db) -> dict:
    counts = db.execute(text("""
        SELECT COUNT(*) AS eligible, COUNT(r.message_id) AS rated,
            COUNT(CASE WHEN r.action = 'helpful' THEN 1 END) AS helpful,
            COUNT(CASE WHEN r.action = 'unhelpful' THEN 1 END) AS unhelpful
        """ + _ANSWER_ROWS)).one()
    handoffs = text("""
        SELECT ticket_id, MIN(created_at) AS requested_at FROM chat_handoffs
        GROUP BY ticket_id
    """).columns(ticket_id=Ticket.id.type, requested_at=Ticket.created_at.type).subquery()
    rows = db.execute(
        select(handoffs.c.requested_at, Ticket.replies)
        .select_from(handoffs).join(Ticket, Ticket.id == handoffs.c.ticket_id)
    )
    handoff_count = replied_count = 0
    reply_seconds = 0.0
    for requested_at, replies in rows:
        handoff_count += 1
        first_reply = min(
            (reply["at"] for reply in (replies or [])
             if isinstance(reply, dict)
             and (reply.get("source") == "human"
                  or (reply.get("source") is None and reply.get("replier") not in ("system", "", None)))
             and reply.get("kind") not in ("system", "transfer")
             and isinstance(reply.get("at"), (int, float))
             and reply["at"] >= requested_at),
            default=None,
        )
        if first_reply is not None:
            replied_count += 1
            reply_seconds += first_reply - requested_at
    return {
        "eligible_answers": counts.eligible,
        "rated_answers": counts.rated,
        "helpful_answers": counts.helpful,
        "unhelpful_answers": counts.unhelpful,
        "feedback_rate": counts.rated / counts.eligible if counts.eligible else None,
        "satisfaction_rate": counts.helpful / counts.rated if counts.rated else None,
        "handoffs": handoff_count,
        "handoffs_with_first_reply": replied_count,
        "average_first_reply_seconds": reply_seconds / replied_count if replied_count else None,
    }


def _sources(value: str | None) -> list[dict]:
    try:
        sources = json.loads(value or "[]")
        return sources if isinstance(sources, list) else []
    except ValueError:
        return []


def list_feedback(offset: int, limit: int, action: str | None) -> dict:
    rows = _RATING_ROWS + (" AND r.action = :action" if action else "")
    params = {"action": action, "offset": offset, "limit": limit}
    with database.SessionLocal() as db:
        total = db.scalar(text("SELECT COUNT(*) " + rows), params)
        page = db.execute(text("""
            SELECT m.id AS message_id, m.conversation_id, r.action, r.reason, r.comment,
                r.updated_at, m.content AS reply, a.sources,
                COALESCE(question.content, (
                    SELECT prior.content FROM messages prior
                    WHERE prior.conversation_id = m.conversation_id
                      AND prior.role = 'user' AND prior.at <= m.at
                    ORDER BY prior.at DESC, prior.id DESC LIMIT 1
                ), '') AS question,
                (SELECT h.ticket_id FROM chat_handoffs h
                    WHERE h.conversation_id = m.conversation_id AND h.message_id = m.id
                    ORDER BY h.created_at DESC, h.ticket_id DESC LIMIT 1) AS ticket_id
            """ + rows + """
            ORDER BY r.updated_at DESC, r.message_id DESC LIMIT :limit OFFSET :offset
        """), params).mappings()
        items = [dict(row, sources=_sources(row["sources"])) for row in page]
        return {"items": items, "total": total, "metrics": _metrics(db)}
