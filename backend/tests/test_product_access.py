import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import database
from backend.api.agent_internal import agent_router
from backend.models import KnowledgeDoc, Order
from backend.models.product_access import catalog_editions, catalog_products, knowledge_editions, order_editions
from backend.services import knowledge, product_access


@pytest.fixture
def scoped_stack(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'scope.db'}")
    database.Base.metadata.create_all(engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(product_access.time, "time", lambda: 100)
    monkeypatch.setenv("AGENT_INTERNAL_TOKEN", "test-scope")
    monkeypatch.setenv("RETRIEVAL_MODE", "keyword")
    monkeypatch.setattr(knowledge.go_client, "search", lambda *args: None)
    with database.SessionLocal() as db, db.begin():
        db.execute(catalog_products.insert(), [{"id": "app-a", "name": "绘图软件"}, {"id": "app-b", "name": "报表软件"}])
        db.execute(catalog_editions.insert(), [
            {"id": "a-pro", "product_id": "app-a", "name": "专业版"},
            {"id": "a-basic", "product_id": "app-a", "name": "基础版"},
            {"id": "b-pro", "product_id": "app-b", "name": "专业版"},
        ])
        for id, user, edition, ends in (
            ("a", "buyer", "a-pro", 120), ("b", "buyer", "a-basic", 100),
            ("c", "other", "b-pro", 120), ("d", "multi", "a-pro", 120), ("e", "multi", "b-pro", 120),
        ):
            db.add(Order(id=id, user_id=user, product_tier="pro", status="active", started_at=1, expires_at=ends))
            db.flush()
            db.execute(order_editions.insert().values(order_id=id, edition_id=edition))
        for id, edition in (("allowed", "a-pro"), ("basic-private", "a-basic"), ("other-private", "b-pro"), ("unmapped", None)):
            db.add(KnowledgeDoc(id=id, title="导出排查", kind="manual", keywords=["导出"], content="导出步骤 " + id))
            db.flush()
            if edition:
                db.execute(knowledge_editions.insert().values(knowledge_id=id, edition_id=edition))
    app = FastAPI()
    app.include_router(agent_router)
    with TestClient(app, headers={"X-Agent-Token": "test-scope"}) as client:
        yield client
    engine.dispose()


@pytest.mark.parametrize("path", ["reply", "stream"])
def test_scoped_chat_exposes_only_owned_version(scoped_stack, path):
    def ask(message, edition="", user="buyer"):
        result = scoped_stack.post(f"/internal/agent/scoped/{path}", json={
            "message": message, "user_id": user, "edition_id": edition,
        })
        assert result.status_code == 200
        if path == "reply":
            return result.json()
        done = next(frame for frame in result.text.split("\n\n") if frame.startswith("event: done\n"))
        return json.loads(done.split("\ndata: ", 1)[1])

    permitted = ask("导出失败")
    assert [entry["id"] for entry in permitted["sources"]] == ["allowed"]
    assert "导出步骤 allowed" in permitted["reply"]
    assert ask("报表软件怎么导出")["sources"] == []
    assert ask("基础版怎么导出")["sources"] == []
    assert ask("导出", "b-pro")["sources"] == []
    assert ask("导出", "a-basic")["sources"] == []
    assert ask("导出", user="new-customer")["sources"] == []
    assert "选择" in ask("导出", user="multi")["reply"]
    assert [entry["id"] for entry in ask("导出", "b-pro", "multi")["sources"]] == ["other-private"]


def test_scoped_retrieval_falls_back_when_embedding_is_down(scoped_stack, monkeypatch):
    class UnavailableEmbedding:
        def embed(self, _query):
            raise ConnectionError("test outage")

    monkeypatch.setattr(knowledge, "configured_embedding", UnavailableEmbedding)
    result = scoped_stack.post("/internal/agent/scoped/reply", json={"message": "导出失败", "user_id": "buyer"}).json()
    assert result["retrieval_mode"] == "keyword"
    assert [entry["id"] for entry in result["sources"]] == ["allowed"]
