"""管理员维护目录、已有订单的版本归属和资料适用范围。"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from backend import database
from backend.models import KnowledgeDoc, Order, SupportKnowledgeDraft, User
from backend.models.product_access import catalog_editions, catalog_products, knowledge_editions, order_editions
from backend.models.support_knowledge import SUPPORT_DOCUMENT_PREFIX


class CatalogInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NamedInput(CatalogInput):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    name: str = Field(min_length=1, max_length=100)


class EditionInput(NamedInput):
    product_id: str = Field(min_length=1, max_length=64)


class OrderAssignment(CatalogInput):
    order_id: str = Field(min_length=1, max_length=64)
    edition_id: str | None = Field(min_length=1, max_length=64)


class KnowledgeAssignment(CatalogInput):
    knowledge_id: str = Field(min_length=1, max_length=64)
    edition_ids: list[str] = Field(max_length=100)


def product_catalog_router(require_admin) -> APIRouter:
    router = APIRouter(prefix="/admin/product-catalog", dependencies=[Depends(require_admin)])

    @router.get("")
    def describe(knowledge_id: str | None = None):
        with database.SessionLocal() as db:
            products = db.execute(select(catalog_products).order_by(catalog_products.c.name)).mappings().all()
            editions = db.execute(select(catalog_editions).order_by(catalog_editions.c.name)).mappings().all()
            assigned = db.scalars(
                select(knowledge_editions.c.edition_id).where(knowledge_editions.c.knowledge_id == knowledge_id)
            ).all() if knowledge_id else []
            return {"products": [dict(row) for row in products], "editions": [dict(row) for row in editions],
                    "edition_ids": assigned}

    @router.post("/products", status_code=201)
    def create_product(data: NamedInput):
        _insert(catalog_products, data.model_dump())
        return data

    @router.post("/editions", status_code=201)
    def create_edition(data: EditionInput):
        _insert(catalog_editions, data.model_dump())
        return data

    @router.get("/order/{order_id}")
    def describe_order(order_id: str):
        with database.SessionLocal() as db:
            item = db.execute(
                select(Order.id, Order.user_id, Order.product_tier, Order.status, Order.expires_at,
                       User.name.label("customer"), order_editions.c.edition_id)
                .select_from(Order.__table__.outerjoin(User.__table__, User.id == Order.user_id)
                             .outerjoin(order_editions, order_editions.c.order_id == Order.id))
                .where(Order.id == order_id)
            ).mappings().one_or_none()
            if item is None:
                raise HTTPException(404, "订单不存在")
            return dict(item)

    @router.put("/order")
    def assign_order(data: OrderAssignment):
        with database.SessionLocal() as db, db.begin():
            if not db.scalar(select(Order.id).where(Order.id == data.order_id).with_for_update()):
                raise HTTPException(404, "订单不存在")
            condition = order_editions.c.order_id == data.order_id
            if data.edition_id is None:
                db.execute(delete(order_editions).where(condition))
            else:
                _require_editions(db, {data.edition_id})
                if db.scalar(select(order_editions.c.order_id).where(condition)):
                    db.execute(update(order_editions).where(condition).values(edition_id=data.edition_id))
                else:
                    db.execute(insert(order_editions).values(order_id=data.order_id, edition_id=data.edition_id))
        return {"ok": True}

    @router.put("/knowledge")
    def assign_knowledge(data: KnowledgeAssignment):
        edition_ids = set(data.edition_ids)
        with database.SessionLocal() as db, db.begin():
            if not db.scalar(select(KnowledgeDoc.id).where(KnowledgeDoc.id == data.knowledge_id).with_for_update()):
                raise HTTPException(404, "资料不存在")
            _require_editions(db, edition_ids)
            if data.knowledge_id.startswith(SUPPORT_DOCUMENT_PREFIX):
                draft = db.scalar(select(SupportKnowledgeDraft).where(
                    SupportKnowledgeDraft.published_knowledge_id == data.knowledge_id
                ).with_for_update())
                if draft is None or draft.status != "published":
                    raise HTTPException(409, "只能在知识库修改当前已发布资料的范围，修订范围请在审核草稿中设置")
                changed = db.execute(update(SupportKnowledgeDraft).where(
                    SupportKnowledgeDraft.id == draft.id,
                    SupportKnowledgeDraft.published_knowledge_id == data.knowledge_id,
                    SupportKnowledgeDraft.status == "published",
                    SupportKnowledgeDraft.revision == draft.revision,
                ).values(edition_ids=sorted(edition_ids), revision=draft.revision + 1)).rowcount
                if changed != 1:
                    raise HTTPException(409, "资料正在修订，请刷新后再修改范围")
            db.execute(delete(knowledge_editions).where(knowledge_editions.c.knowledge_id == data.knowledge_id))
            if edition_ids:
                db.execute(insert(knowledge_editions), [
                    {"knowledge_id": data.knowledge_id, "edition_id": edition_id} for edition_id in sorted(edition_ids)
                ])
        return {"ok": True}

    return router


def _insert(table, values):
    try:
        with database.SessionLocal() as db, db.begin():
            if table is catalog_editions and not db.scalar(
                select(catalog_products.c.id).where(catalog_products.c.id == values["product_id"])
            ):
                raise HTTPException(404, "产品不存在")
            db.execute(insert(table).values(**values))
    except IntegrityError as exc:
        raise HTTPException(409, "编号或名称已存在") from exc


def _require_editions(db, ids):
    if ids and set(db.scalars(select(catalog_editions.c.id).where(catalog_editions.c.id.in_(ids)))) != ids:
        raise HTTPException(422, "有版本不存在，请刷新目录")
