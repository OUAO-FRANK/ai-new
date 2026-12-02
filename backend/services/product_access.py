"""只使用当前客户有权访问的产品资料。"""

import re
import time
import unicodedata
from dataclasses import dataclass

from sqlalchemy import select

from backend import database
from backend.models import KnowledgeDoc, Order
from backend.models.product_access import catalog_editions, catalog_products, knowledge_editions, order_editions, validate_editions
from backend.schemas.knowledge import IngestRequest
from backend.services import citations, ingest, knowledge


@dataclass
class ProductReply:
    reply: str
    sources: list[dict]
    suggest_ticket: bool
    trace: list[dict]
    retrieval_mode: str = "none"

    def to_dict(self):
        return {
            "reply": self.reply, "sources": self.sources, "suggest_ticket": self.suggest_ticket,
            "trace": self.trace, "retrieval_mode": self.retrieval_mode, "terminal": "completed",
        }


def purchased_editions(db, user_id: str, now: float):
    return db.execute(
        select(catalog_editions.c.id, catalog_editions.c.name, catalog_products.c.name.label("product"))
        .select_from(Order.__table__.join(order_editions).join(catalog_editions).join(catalog_products))
        .where(Order.user_id == user_id, Order.status == "active", Order.started_at <= now, Order.expires_at > now)
        .distinct()
    ).mappings().all()


def _mentions(question: str, label: str) -> bool:
    value = unicodedata.normalize("NFKC", label).casefold()
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(value) + r"(?![a-z0-9])", question)) if value.isascii() else value in question


def _out_of_scope(db, question: str, selected) -> bool:
    question = unicodedata.normalize("NFKC", question).casefold()
    for product in db.execute(select(catalog_products.c.id, catalog_products.c.name)):
        if product.name != selected["product"] and any(_mentions(question, term) for term in product):
            return True
    editions = db.execute(
        select(catalog_editions.c.id, catalog_editions.c.name, catalog_products.c.name.label("product"))
        .select_from(catalog_editions.join(catalog_products))
    )
    return any(
        edition.id != selected["id"] and (
            _mentions(question, edition.id)
            or edition.product == selected["product"] and _mentions(question, edition.name)
        )
        for edition in editions
    )


def _edition_corpus(db, edition_id: str) -> list[dict]:
    docs = db.scalars(
        select(KnowledgeDoc).join(knowledge_editions)
        .where(knowledge_editions.c.edition_id == edition_id, knowledge._active_document())
        .order_by(KnowledgeDoc.id)
    ).all()
    return [doc.to_dict() for doc in docs]


def preview_upload(query: str, edition_id: str, request: IngestRequest) -> dict:
    fingerprint = ingest.content_fingerprint(request.title, request.content)
    with database.SessionLocal() as db:
        scope = validate_editions(db, request.edition_ids or [])
        existing = db.query(KnowledgeDoc).filter_by(fingerprint=fingerprint).first()
        existing_id = existing.id if existing else None
        if existing_id:
            ingest.require_existing_scope(db, existing_id, request.edition_ids)
    if existing_id:
        return preview_edition(query, edition_id, existing_id)

    document_id = "k-preview-" + fingerprint[:32]
    candidate = {
        "id": document_id, "title": request.title, "kind": request.kind, "content": request.content,
        "keywords": ingest.document_keywords(request.title, request.keywords),
    } if edition_id in scope else None
    return preview_edition(query, edition_id, document_id, candidate)


def _requests_handoff(question: str) -> bool:
    return any(term in question for term in ("转人工", "人工客服", "联系客服"))


def preview_edition(query: str, edition_id: str, document_id: str, candidate: dict | None = None) -> dict:
    """模拟持有指定版本的客户，临时加入尚未发布的资料。"""
    with database.SessionLocal() as db:
        edition = db.execute(
            select(catalog_editions.c.id, catalog_editions.c.name, catalog_products.c.name.label("product"))
            .select_from(catalog_editions.join(catalog_products)).where(catalog_editions.c.id == edition_id)
        ).mappings().one_or_none()
        if edition is None:
            raise ValueError("版本不存在，请刷新产品目录")
        outside = _out_of_scope(db, query, edition)
        handoff = not outside and _requests_handoff(query)
        corpus = [] if outside or handoff else _edition_corpus(db, edition_id)
    if candidate and not (outside or handoff):
        corpus = sorted([doc for doc in corpus if doc["id"] != document_id] + [candidate], key=lambda doc: doc["id"])
    hits, mode = ([], "none") if outside or handoff else knowledge.search_scoped(query, corpus)
    return {
        "edition_id": edition_id, "outside_edition": outside, "handoff_requested": handoff, "retrieval_mode": mode,
        "matched": any(hit["id"] == document_id for hit in hits), "knowledge_id": document_id,
        "items": [{"id": hit["id"], "title": hit["title"]} for hit in hits],
    }


def answer(user_id: str, question: str, edition_id: str) -> ProductReply:
    def stop(reason, message, handoff=False):
        return ProductReply(message, [], handoff, [{"kind": "stopped", "reason": reason}])

    if user_id == "anonymous":
        return stop("login_required", "请登录后查询已购产品。")
    with database.SessionLocal() as db:
        purchased = purchased_editions(db, user_id, time.time())
        if not purchased:
            return stop("no_entitlement", "当前账号没有处于服务期内的已授权产品。", True)
        if not edition_id and len(purchased) > 1:
            return stop("select_edition", "请先在对话顶部选择要咨询的产品和版本。")
        selected = next((item for item in purchased if item["id"] == edition_id), None) if edition_id else purchased[0]
        if selected is None or _out_of_scope(db, question, selected):
            return stop("outside_edition", "我只能回答服务期内、当前所选产品与版本的问题。请核对问题或切换已购产品。")
        if _requests_handoff(question):
            return stop("handoff_requested", "可以提交人工工单，由客服继续处理。", True)
        corpus = _edition_corpus(db, selected["id"])

    hits, mode = knowledge.search_scoped(question, corpus)
    if not hits:
        return stop("no_evidence", "当前版本的资料里没有找到可引用的解法。您可以补充具体报错，或提交人工工单。", True)
    registry = citations.SourceRegistry()
    blocks = []
    for hit in hits:
        registry.register(hit)
        content = hit["content"].strip()
        excerpt = content[:500] + ("…" if len(content) > 500 else "")
        blocks.append(f"《{hit['title']}》\n{excerpt}")
    return ProductReply(
        f"以下是 {selected['product']} · {selected['name']} 的相关资料摘录：\n\n" + "\n\n".join(blocks),
        citations.public_sources(registry), False,
        [{"kind": "observe", "count": len(hits), "stage": "scoped_retrieval"}], mode,
    )
