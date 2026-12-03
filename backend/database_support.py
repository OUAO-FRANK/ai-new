"""Import the versioned PostgreSQL and Redis support catalog on demand."""

import argparse
import hashlib
import json
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend import database
from backend.models import Order, Product, User
from backend.models.product_access import catalog_editions, catalog_products, order_editions
from backend.services.ingest import ingest


PACK = Path(__file__).with_name("database_support.json")
TEST_TIER = "test-technical-support"
TEST_TIER_NAME = "测试技术支持授权"


def _ensure_catalog_row(db, table, **values):
    row = db.execute(select(table).where(table.c.id == values["id"])).mappings().one_or_none()
    if row is None:
        db.execute(table.insert().values(**values))
    elif row != values:
        raise ValueError(f"目录编号 {values['id']} 已被不同的产品或版本使用。")


def _grant_test_access(db, user_id, edition_ids):
    tier = db.get(Product, TEST_TIER)
    if tier is None:
        db.add(Product(id=TEST_TIER, name=TEST_TIER_NAME, features=[]))
    elif tier.name != TEST_TIER_NAME:
        raise ValueError(f"订单档位 {TEST_TIER} 已被其他产品使用。")

    owner_key = hashlib.sha256(user_id.encode()).hexdigest()[:16]
    now = time.time()
    for edition_id in edition_ids:
        order_id = f"test-{owner_key}-{edition_id}"
        order = db.get(Order, order_id)
        scope = db.scalar(select(order_editions.c.edition_id).where(order_editions.c.order_id == order_id))
        if order is not None:
            if order.user_id != user_id or order.product_tier != TEST_TIER or scope != edition_id:
                raise ValueError(f"订单号 {order_id} 已被其他授权记录使用。")
            continue
        db.add(Order(id=order_id, user_id=user_id, product_tier=TEST_TIER,
                     status="active", started_at=now, expires_at=now + 180 * 86400))
        db.flush()
        db.execute(order_editions.insert().values(order_id=order_id, edition_id=edition_id))


def import_database_support(grant_to: str | None = None) -> tuple[int, int, int]:
    """Register official manuals and optionally grant a test customer access for 180 days."""
    products = json.loads(PACK.read_text(encoding="utf-8"))
    manuals = []
    with database.SessionLocal.begin() as db:
        user_id = None
        if grant_to is not None:
            user = db.scalar(select(User).where(User.username == grant_to))
            if user is None or not user.is_customer:
                raise ValueError(f"{grant_to} 必须是已存在的客户账号。")
            user_id = user.id
        for product in products:
            product_id = product["id"]
            _ensure_catalog_row(db, catalog_products, id=product_id, name=product["name"])
            for version, references in product["manuals"].items():
                edition_id = product_id + "-" + version.replace(".", "-")
                _ensure_catalog_row(db, catalog_editions, id=edition_id, product_id=product_id, name=version)
                title = f"{product['name']} {version} {product['manual_type']}"
                manuals.append((edition_id, title, product["name"], version, references))

    created = 0
    for edition_id, title, name, version, references in manuals:
        content = "\n\n".join(f"{label}\n{url}" for label, url in references.items())
        result = ingest(title=title, kind="manual", content=content,
                        keywords=[name, version, "官方文档", "官方手册", "命令参考", "发布说明"],
                        edition_ids=[edition_id])
        created += result.created

    if user_id is not None:
        with database.SessionLocal.begin() as db:
            user = db.get(User, user_id)
            if user is None or not user.is_customer:
                raise ValueError(f"{grant_to} 已不可用于客户测试授权。")
            _grant_test_access(db, user_id, [edition_id for edition_id, *_ in manuals])
    return len(products), len(manuals), created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grant-to", metavar="USERNAME", help="为指定客户添加测试技术支持授权")
    args = parser.parse_args()
    try:
        products, versions, created = import_database_support(args.grant_to)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except IntegrityError:
        parser.exit(1, "产品、版本或订单出现唯一键冲突。请核对目录是否已有同名记录，再重试。\n")
    print(f"已就绪：{products} 款产品，{versions} 个版本，本次新增 {created} 条知识。")
    if args.grant_to:
        print(f"已核对 {args.grant_to} 的测试技术支持授权。")


if __name__ == "__main__":
    main()
