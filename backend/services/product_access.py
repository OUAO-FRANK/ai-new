"""只使用当前客户有权访问的产品资料。"""

import json
import re
import time
import unicodedata
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import aliased

from backend import database
from backend.models import Conversation, KnowledgeDoc, Message, Order
from backend.models.answer_feedback import AnswerContext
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
    edition_id: str = ""

    def to_dict(self):
        return {
            "reply": self.reply, "sources": self.sources, "suggest_ticket": self.suggest_ticket,
            "trace": self.trace, "retrieval_mode": self.retrieval_mode, "terminal": "completed",
            "edition_id": self.edition_id,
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


_STEP_NUMBER = r"(?:[一二三四五六七八九十两]|[1-9][0-9]?)"
_FOLLOW_UP_ENDING = r"(?:呢|是什么|(?:应?该)?怎么(?:办|做|操作|处理|解决))?"
_FAILURE = r"(?:不行|没用|没有用|没解决|未解决|失败|报错)"
_FOLLOW_UP = re.compile(
    r"(?:(?:那|请问)\s*)?"
    rf"(?:(?P<retry>(?:(?:还是|仍然|依然|仍|依旧)\s*{_FAILURE}"
    rf"(?:\s*[:：]?\s*[a-z]*\d[\w.-]{{0,23}})?|{_FAILURE}))"
    rf"|第\s*(?P<ordinal>{_STEP_NUMBER})\s*步{_FOLLOW_UP_ENDING}"
    rf"|(?:然后|接下来|下[一1]?步|上[一1]?步|这[一1]?步){_FOLLOW_UP_ENDING})"
)
_STEP_LINE = re.compile(
    rf"^[ \t]*(?:#{{1,6}}[ \t]+)?"
    rf"(?:第[ \t]*({_STEP_NUMBER})[ \t]*步|步骤[ \t]*({_STEP_NUMBER})(?![0-9])"
    rf"|({_STEP_NUMBER})[.)、])"
)
_CHINESE_STEPS = dict(zip("一二三四五六七八九十两", (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 2)))


def _match_follow_up(question: str) -> re.Match[str] | None:
    normalized = unicodedata.normalize("NFKC", question).casefold().strip().rstrip("!?。！？. ").strip()
    return _FOLLOW_UP.fullmatch(normalized)


def _source_ids(raw: str | None) -> list[str]:
    try:
        sources = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(sources, list):
        return []
    return [source["id"] for source in sources
            if isinstance(source, dict) and isinstance(source.get("id"), str) and source["id"]]


def _follow_up_context(db, user_id: str, conversation_id: str, edition_id: str) -> tuple[str, str, set[str]]:
    if not conversation_id:
        return "", "", set()
    question = aliased(Message)
    turns = db.execute(
        select(AnswerContext.edition_id, AnswerContext.sources, question.content)
        .select_from(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .outerjoin(AnswerContext, AnswerContext.message_id == Message.id)
        .outerjoin(question, (question.id == AnswerContext.question_message_id)
                   & (question.conversation_id == Message.conversation_id) & (question.role == "user"))
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id, Message.role == "assistant")
        .order_by(Message.at.desc(), Message.id.desc()).limit(8)
    )
    seen: set[str] = set()
    primary_source = ""
    for prior_edition, sources, content in turns:
        if prior_edition != edition_id or not content or not content.strip():
            break
        ids = _source_ids(sources)
        if ids and not primary_source:
            primary_source = ids[0]
        seen.update(ids)
        if _match_follow_up(content):
            continue
        # 最近的独立问题即使没有命中，也已开启新的排查主题。
        if ids:
            return content.strip()[:600], primary_source, seen
        break
    return "", "", set()


def _step_number(value: str) -> int:
    return int(value) if value.isascii() else _CHINESE_STEPS[value]


def _excerpt(text: str) -> str:
    return text[:500] + ("…" if len(text) > 500 else "")


def _numbered_step(content: str, ordinal: int) -> str:
    lines = content.splitlines()
    for position, line in enumerate(lines):
        match = _STEP_LINE.match(unicodedata.normalize("NFKC", line))
        if not match or _step_number(next(value for value in match.groups() if value)) != ordinal:
            continue
        section = [line.strip()]
        for continuation in lines[position + 1:position + 13]:
            candidate = unicodedata.normalize("NFKC", continuation)
            if _STEP_LINE.match(candidate) or candidate.lstrip().startswith("#"):
                break
            section.append(continuation.strip())
        return _excerpt("\n".join(section).strip())
    return ""


def answer(user_id: str, question: str, edition_id: str, conversation_id: str = "") -> ProductReply:
    def stop(reason, message, handoff=False, *, authorized_edition=""):
        return ProductReply(message, [], handoff, [{"kind": "stopped", "reason": reason}], edition_id=authorized_edition)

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
        authorized_edition = selected["id"]
        if _requests_handoff(question):
            return stop("handoff_requested", "可以提交人工工单，由客服继续处理。", True,
                        authorized_edition=authorized_edition)
        follow_up = _match_follow_up(question)
        retry = follow_up is not None and follow_up["retry"] is not None
        requested_step = follow_up["ordinal"] if follow_up else None
        context, primary_source, seen = "", "", set()
        if follow_up:
            context, primary_source, seen = _follow_up_context(db, user_id, conversation_id, authorized_edition)
            if not context:
                message = ("请补充正在排查的功能、已尝试的步骤及完整报错，或提交人工工单继续排查。"
                           if retry else "请补充正在排查的功能、卡在哪一步或具体报错，我会继续查找解法。")
                return stop("needs_follow_up_context", message, retry, authorized_edition=authorized_edition)
            if not retry and not requested_step:
                return stop("needs_step_position", "你刚完成了哪一步？可以告诉我步骤编号或画面上的报错。",
                            authorized_edition=authorized_edition)
        corpus = _edition_corpus(db, authorized_edition)

    steps = {}
    if requested_step:
        ordinal = _step_number(requested_step)
        steps = {doc["id"]: step for doc in corpus if doc["id"] == primary_source
                 and (step := _numbered_step(doc["content"], ordinal))}
        corpus = [doc for doc in corpus if doc["id"] in steps]
    if retry:
        corpus = [doc for doc in corpus if doc["id"] not in seen]

    query = f"{context}\n{question}" if context else question
    hits, mode = knowledge.search_scoped(query, corpus) if corpus else ([], "none")
    if not hits:
        if requested_step:
            return stop("requested_step_not_found", f"最近的排查资料中找不到可引用的第{requested_step}步。请告诉我你在看哪份说明，或描述当前界面。",
                        authorized_edition=authorized_edition)
        if retry:
            return stop("no_new_evidence", "暂无可引用的新解法。请补充已尝试的步骤及完整报错，或提交人工工单继续排查。", True,
                        authorized_edition=authorized_edition)
        return stop("no_evidence", "当前版本的资料里没有找到可引用的解法。您可以补充具体报错，或提交人工工单。", True,
                    authorized_edition=authorized_edition)
    registry = citations.SourceRegistry()
    blocks = []
    for hit in hits:
        registry.register(hit)
        excerpt = steps[hit["id"]] if requested_step else _excerpt(hit["content"].strip())
        blocks.append(f"《{hit['title']}》\n{excerpt}")
    if requested_step:
        intro = f"以下是 {selected['product']} · {selected['name']} 排查资料中的第{requested_step}步："
    elif retry:
        intro = f"以下是 {selected['product']} · {selected['name']} 尚未展示的排查资料："
    else:
        intro = f"以下是 {selected['product']} · {selected['name']} 的相关资料摘录："
    stage = "contextual_scoped_retrieval" if context else "scoped_retrieval"
    return ProductReply(
        intro + "\n\n" + "\n\n".join(blocks), citations.public_sources(registry), False,
        [{"kind": "observe", "count": len(hits), "stage": stage}], mode, authorized_edition,
    )
