"""保存 Agent 执行记录。"""
from alembic import op
import sqlalchemy as sa
from backend.database import DB_TIMESTAMP

revision = "b96e23a4517d"
down_revision = "d7e9c201af36"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("agent_executions"):
        return
    op.create_table("agent_executions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("message_id", sa.String(64), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(64), nullable=False),
        sa.Column("conversation_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("retrieval_mode", sa.String(32), nullable=False),
        sa.Column("duration_ms", DB_TIMESTAMP, nullable=False),
        sa.Column("suggest_ticket", sa.Boolean(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("created_at", DB_TIMESTAMP, nullable=False))
    op.create_index("ix_agent_executions_message_id", "agent_executions", ["message_id"])
    op.create_index("ix_agent_executions_created_at", "agent_executions", ["created_at"])


def downgrade():
    raise RuntimeError("不支持自动回退，以保留执行记录。")
