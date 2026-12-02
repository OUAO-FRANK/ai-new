"""保存工单知识草稿的适用版本。"""

import sqlalchemy as sa
from alembic import op

revision = "e418fa21c936"
down_revision = "c714e321ea03"
branch_labels = None
depends_on = None


def upgrade():
    columns = sa.inspect(op.get_bind()).get_columns("support_knowledge_drafts")
    if any(column["name"] == "edition_ids" for column in columns):
        return
    op.add_column("support_knowledge_drafts", sa.Column("edition_ids", sa.JSON(none_as_null=True), nullable=True))


def downgrade():
    raise RuntimeError("不支持自动回退，以保留草稿适用版本。")
