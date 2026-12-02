"""记录回答所用的已授权产品版本。"""

import sqlalchemy as sa
from alembic import op


revision = "f2d9a10c7e45"
down_revision = "e418fa21c936"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    columns = inspector.get_columns("answer_context")
    if not any(column["name"] == "edition_id" for column in columns):
        op.add_column("answer_context", sa.Column("edition_id", sa.String(64), nullable=True))

    index = "ix_messages_conversation_role_at_id"
    if not any(item["name"] == index for item in inspector.get_indexes("messages")):
        op.create_index(index, "messages", ["conversation_id", "role", "at", "id"])


def downgrade():
    raise RuntimeError("不支持自动回退，以保留回答的产品版本。")
