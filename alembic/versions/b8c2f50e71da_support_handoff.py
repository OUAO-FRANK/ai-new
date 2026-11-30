"""Store durable answer ratings, turn context and human handoffs."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DOUBLE, MEDIUMTEXT

revision = "b8c2f50e71da"
down_revision = "a239d2e40112"
branch_labels = None
depends_on = None

timestamp = sa.Float().with_variant(DOUBLE(asdecimal=False), "mysql")
source_json = sa.Text().with_variant(MEDIUMTEXT(), "mysql")


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("answer_ratings"):
        op.create_table(
            "answer_ratings",
            sa.Column("message_id", sa.String(64), sa.ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("action", sa.String(16), nullable=False),
            sa.Column("reason", sa.String(32), nullable=False),
            sa.Column("comment", sa.String(500), nullable=False),
            sa.Column("created_at", timestamp, nullable=False),
            sa.Column("updated_at", timestamp, nullable=False),
        )
    if not inspector.has_table("answer_context"):
        op.create_table(
            "answer_context",
            sa.Column("message_id", sa.String(64), sa.ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("question_message_id", sa.String(64), sa.ForeignKey("messages.id", ondelete="CASCADE"),
                      nullable=False, unique=True),
            sa.Column("sources", source_json, nullable=False),
            sa.Column("tried_step", sa.String(255), nullable=False),
        )
    if not inspector.has_table("chat_handoffs"):
        op.create_table(
            "chat_handoffs",
            sa.Column("conversation_id", sa.String(64), sa.ForeignKey("conversations.id", ondelete="CASCADE"),
                      primary_key=True),
            sa.Column("request_key", sa.String(64), primary_key=True),
            sa.Column("message_id", sa.String(64), sa.ForeignKey("messages.id", ondelete="SET NULL")),
            sa.Column("ticket_id", sa.String(64), sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", timestamp, nullable=False),
        )
        op.create_index("ix_chat_handoffs_message_id", "chat_handoffs", ["message_id"])
        op.create_index("ix_chat_handoffs_ticket_id", "chat_handoffs", ["ticket_id"])

    bind.execute(sa.text("""
        INSERT INTO answer_ratings (message_id, action, reason, comment, created_at, updated_at)
        SELECT ranked.message_id, ranked.action, '', '', ranked.first_at, ranked.created_at
        FROM (
            SELECT f.message_id, f.action, f.created_at,
                   MIN(f.created_at) OVER (PARTITION BY f.message_id) AS first_at,
                   ROW_NUMBER() OVER (PARTITION BY f.message_id ORDER BY f.created_at DESC, f.id DESC) AS recency
            FROM answer_feedback AS f
            JOIN messages AS m ON m.id = f.message_id AND m.role = 'assistant'
            JOIN conversations AS c ON c.id = m.conversation_id AND c.user_id = f.user_id
            WHERE f.action IN ('helpful', 'unhelpful')
        ) AS ranked
        LEFT JOIN answer_ratings AS current_rating ON current_rating.message_id = ranked.message_id
        WHERE ranked.recency = 1 AND current_rating.message_id IS NULL
    """))


def downgrade():
    raise RuntimeError("不支持自动回退，以保留评价和人工工单关联。")
