"""产品目录、订单授权和知识适用版本。"""

from sqlalchemy import Column, ForeignKey, String, Table, UniqueConstraint, select

from backend.database import Base

catalog_products = Table(
    "catalog_products", Base.metadata,
    Column("id", String(64), primary_key=True),
    Column("name", String(100), nullable=False, unique=True),
)
catalog_editions = Table(
    "catalog_editions", Base.metadata,
    Column("id", String(64), primary_key=True),
    Column("product_id", String(64), ForeignKey("catalog_products.id"), nullable=False),
    Column("name", String(100), nullable=False),
    UniqueConstraint("product_id", "name", name="uq_catalog_edition_name"),
)
order_editions = Table(
    "order_editions", Base.metadata,
    Column("order_id", String(64), ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True),
    Column("edition_id", String(64), ForeignKey("catalog_editions.id"), nullable=False),
)
knowledge_editions = Table(
    "knowledge_editions", Base.metadata,
    Column("knowledge_id", String(64), ForeignKey("knowledge_docs.id", ondelete="CASCADE"), primary_key=True),
    Column("edition_id", String(64), ForeignKey("catalog_editions.id"), primary_key=True),
)



def validate_editions(db, ids: list[str]) -> list[str]:
    selected = sorted(set(ids))
    if selected and set(db.scalars(select(catalog_editions.c.id).where(catalog_editions.c.id.in_(selected)))) != set(selected):
        raise ValueError("有版本不存在，请刷新产品目录")
    return selected
