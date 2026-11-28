"""保存客户对 AI 答复的反馈事件。"""
from alembic import op
import sqlalchemy as sa

revision = "a239d2e40112"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("answer_feedback"):
        return
    op.create_table(
        "answer_feedback",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("message_id", sa.String(64), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
    )
    op.create_index("ix_answer_feedback_message_id", "answer_feedback", ["message_id"])


def downgrade():
    raise RuntimeError("不支持自动回退，以保留客户反馈数据。")
