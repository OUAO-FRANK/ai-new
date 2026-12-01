"""Validate the deployed gateway contract. Fixture checks are for disposable deployments."""
import argparse
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(base, path, *, token=None, payload=None):
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(base + path, json.dumps(payload).encode() if payload is not None else None, headers)
    try:
        with urlopen(req, timeout=30) as response:
            return response.status, response.read().decode()
    except HTTPError as exc:
        return exc.code, exc.read().decode()


def require(condition, check):
    if not condition:
        raise RuntimeError(f"部署检查失败：{check}")


def check_gateway(base):
    status, body = request(base, "/health")
    data = json.loads(body)
    require(status == 200 and data.get("status") == "ok" and data.get("backend", {}).get("status") == "ok", "网关和 Python")
    require(all(data.get("services", {}).get(name) == "ok" for name in ("business", "retrieval")), "Go 上游")
    for path, marker in (("/", 'id="consultEdition"'), ("/product-catalog", 'id="knowledgeForm"')):
        status, body = request(base, path)
        require(status == 200 and marker in body, path)
    for path, expected in (("/api/my-products", 401), ("/api/admin/product-catalog", 403), ("/api/sources/k-export", 404)):
        require(request(base, path)[0] == expected, path + " 匿名访问")
    require(request(base, "/api/chat", payload={"message": "导出失败"})[0] == 401, "匿名对话须登录")


def check_fixtures(base):
    status, body = request(base, "/api/login", payload={
        "username": "customer", "password": os.environ["SEED_CUSTOMER_PASSWORD"],
    })
    require(status == 200, "演示客户登录")
    token = json.loads(body)["token"]
    status, body = request(base, "/api/my-products", token=token)
    require(status == 200 and any(row["edition_id"] == "demo-pro" and row["can_ask"]
                                  for row in json.loads(body)["items"]), "读取演示订单授权")
    status, body = request(base, "/api/chat", token=token, payload={"message": "导出失败", "edition_id": "demo-pro"})
    answer = json.loads(body)
    require(status == 200 and any(s["id"] == "k-export" for s in answer["sources"]), "已购版本检索")
    require(request(base, "/api/sources/k-export", token=token)[0] == 200, "已授权原文")
    status, body = request(base, "/api/chat/stream", token=token,
                           payload={"message": "基础版怎么导出", "edition_id": "demo-basic"})
    frames = [frame for frame in body.split("\n\n") if frame.startswith("event: done\n")]
    require(status == 200 and len(frames) == 1, "流式完成帧")
    refused = json.loads(frames[0].split("\ndata: ", 1)[1])
    require(not refused["sources"] and "只能回答" in refused["reply"], "流式拒绝未购版本")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    for attempt in range(20):
        try:
            check_gateway(base)
            break
        except (RuntimeError, ValueError, URLError):
            if attempt == 19:
                raise
            time.sleep(2)
    if args.demo:
        check_fixtures(base)
    print("部署检查通过")


if __name__ == "__main__":
    main()
