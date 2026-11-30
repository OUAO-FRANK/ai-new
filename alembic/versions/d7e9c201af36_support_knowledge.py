"""Store review state and provenance for support knowledge."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "d7e9c201af36"
down_revision = "b8c2f50e71da"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("support_knowledge_drafts"):
        return
    timestamp = sa.Float().with_variant(mysql.DOUBLE(asdecimal=False), "mysql")
    op.create_table(
        "support_knowledge_drafts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("ticket_id", sa.String(64), sa.ForeignKey("tickets.id"), nullable=False, unique=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source", sa.String(255), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated_at", timestamp, nullable=False),
        sa.Column("updated_by", sa.String(255), nullable=False),
        sa.Column("published_at", timestamp),
        sa.Column("published_by", sa.String(255)),
        sa.Column("withdrawn_at", timestamp),
        sa.Column("withdrawn_by", sa.String(255)),
    )


def downgrade():
    raise RuntimeError("不支持自动回退，以保留知识审核记录和下架状态。")
