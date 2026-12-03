"""Track the knowledge document currently published by a support draft."""

import sqlalchemy as sa
from alembic import op


revision = "62f03abc4971"
down_revision = "f2d9a10c7e45"
branch_labels = None
depends_on = None


def upgrade():
    table = "support_knowledge_drafts"
    column = "published_knowledge_id"
    bind = op.get_bind()
    if not any(item["name"] == column for item in sa.inspect(bind).get_columns(table)):
        op.add_column(table, sa.Column(column, sa.String(64), nullable=True))
    op.execute(
        sa.text(
            "UPDATE support_knowledge_drafts SET published_knowledge_id = id "
            "WHERE published_knowledge_id IS NULL AND status IN ('published', 'withdrawn')"
        )
    )
    index = "ix_support_knowledge_drafts_published_knowledge_id"
    if not any(item["name"] == index for item in sa.inspect(bind).get_indexes(table)):
        op.create_index(index, table, [column])


def downgrade():
    raise RuntimeError("不支持自动回退，以保留已发布的知识修订。")
