"""新增业务产品目录与订单、知识版本关联。"""

from alembic import op

from backend.models.product_access import catalog_editions, catalog_products, knowledge_editions, order_editions

revision = "c714e321ea03"
down_revision = "b96e23a4517d"
branch_labels = None
depends_on = None


def upgrade():
    for table in (catalog_products, catalog_editions, order_editions, knowledge_editions):
        table.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("不支持自动回退产品授权迁移，以保留订单与知识归属。")
