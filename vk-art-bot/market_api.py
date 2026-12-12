"""Shared marketplace API and optional Mini App static host."""

import base64
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode
from uuid import UUID

from aiohttp import web

from art_orders import add_art_order_routes
from miniapp_admin import add_admin_routes, initialize_admin_database, role_for, valid_id


CATEGORIES = {"weapon", "shield", "head", "body", "pants", "legs", "mod", "limit", "misc"}
ROOT = Path(__file__).resolve().parent


def verify_user(authorization, secret, app_id):
    if not authorization.startswith("VK ") or len(authorization) > 8192:
        raise web.HTTPUnauthorized(text="Откройте приложение заново через VK.")
    pairs = parse_qsl(authorization[3:], keep_blank_values=True)
    params = dict(pairs)
    if len(params) != len(pairs):
        raise web.HTTPUnauthorized(text="Повторяющиеся параметры запуска VK.")
    signed = sorted((key, value) for key, value in pairs if key.startswith("vk_"))
    digest = hmac.new(secret.encode(), urlencode(signed).encode(), hashlib.sha256).digest()
    signature = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    if not hmac.compare_digest(params.get("sign", "").encode(), signature.encode()):
        raise web.HTTPUnauthorized(text="Не удалось проверить подпись VK.")
    try:
        user_id = int(params["vk_user_id"])
        issued_at = int(params["vk_ts"])
    except (KeyError, ValueError):
        raise web.HTTPUnauthorized(text="Некорректные параметры запуска VK.")
    age = int(time.time()) - issued_at
    if params.get("vk_app_id") != app_id or not valid_id(user_id) or age < -60 or age > 86400:
        raise web.HTTPUnauthorized(text="Откройте приложение заново через VK.")
    return user_id


def text_field(data, key, limit, required=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise web.HTTPBadRequest(text=f"Проверьте поле {key} (до {limit} символов).")
    return value.strip()


def validate_batch(data):
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text="Ожидается объект с лотами.")
    try:
        request_id = str(UUID(data["requestId"]))
    except (KeyError, ValueError, TypeError, AttributeError):
        raise web.HTTPBadRequest(text="Некорректный идентификатор публикации.")
    lots = data.get("lots")
    if not isinstance(lots, list) or not 1 <= len(lots) <= 20:
        raise web.HTTPBadRequest(text="За один раз можно опубликовать от 1 до 20 лотов.")
    seller = text_field(data, "seller", 100, required=True)
    normalized = []
    for lot in lots:
        if (not isinstance(lot, dict) or not isinstance(lot.get("category"), str)
                or lot["category"] not in CATEGORIES):
            raise web.HTTPBadRequest(text="Выберите категорию предмета.")
        normalized.append({
            "title": text_field(lot, "title", 500, required=True),
            "category": lot["category"],
            "priceCores": text_field(lot, "priceCores", 100),
            "priceRnd": text_field(lot, "priceRnd", 100),
        })
    return request_id, seller, normalized


def initialize_database(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS lots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seller_id INTEGER NOT NULL,
                seller TEXT NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                price_cores TEXT NOT NULL,
                price_rnd TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS publications (
                seller_id INTEGER NOT NULL,
                request_id TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                PRIMARY KEY (seller_id, request_id)
            );
            CREATE TABLE IF NOT EXISTS market_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                revision INTEGER NOT NULL
            );
            INSERT OR IGNORE INTO market_state VALUES (1, 0);
        """)


def snapshot(db):
    rows = db.execute("SELECT * FROM lots ORDER BY id DESC").fetchall()
    items = [{
        "id": row["id"],
        "sellerId": row["seller_id"],
        "seller": row["seller"],
        "sellerContact": f"@id{row['seller_id']}",
        "title": row["title"],
        "category": row["category"],
        "priceCores": row["price_cores"],
        "priceRnd": row["price_rnd"],
        "date": row["created_at"],
        "guild": "",
    } for row in rows]
    revision = db.execute("SELECT revision FROM market_state WHERE id = 1").fetchone()[0]
    return {"items": items, "revision": revision}


def create_app(database_path, secret, app_id, allowed_origins=(), admin_ids=(), serve_static=True,
               *, owner_id=208825850, legacy_clan_settings=None, orders_dir=None):
    if not secret or not app_id:
        raise ValueError("Задайте VK_APP_SECRET и VK_APP_ID.")
    initialize_database(database_path)
    initialize_admin_database(database_path, owner_id, admin_ids, legacy_clan_settings)

    def authenticate(request):
        return verify_user(request.headers.get("Authorization", ""), secret, str(app_id))

    @web.middleware
    async def errors_and_cors(request, handler):
        origin = request.headers.get("Origin")
        # TLS may terminate at a reverse proxy which preserves the public Host.
        same_origin = origin in {f"http://{request.host}", f"https://{request.host}"}
        cors = origin and not same_origin
        try:
            if cors and origin not in allowed_origins:
                raise web.HTTPForbidden(text="Этот адрес приложения не разрешён.")
            response = await handler(request)
        except web.HTTPException as error:
            response = web.json_response({"error": error.text}, status=error.status)
        except sqlite3.Error:
            logging.exception("Mini App database operation failed")
            response = web.json_response({"error": "Хранилище недоступно. Повторите запрос."}, status=503)
        if cors and origin in allowed_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
            response.headers["Vary"] = "Origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    async def market(request):
        if request.method == "OPTIONS":
            return web.Response(status=204)
        user_id = None
        data = None
        if request.method != "GET":
            user_id = authenticate(request)
        if request.method == "POST":
            try:
                data = validate_batch(await request.json())
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise web.HTTPBadRequest(text="Не удалось прочитать данные лотов.")
        with closing(sqlite3.connect(database_path)) as db, db:
            db.row_factory = sqlite3.Row
            # Read revision and items in one transaction. Writers serialize complete batches.
            db.execute("BEGIN" if request.method == "GET" else "BEGIN IMMEDIATE")
            if request.method == "POST":
                request_id, seller, lots = data
                payload_hash = hashlib.sha256(
                    json.dumps([seller, lots], ensure_ascii=False, sort_keys=True).encode()
                ).hexdigest()
                previous = db.execute(
                    "SELECT payload_hash FROM publications WHERE seller_id = ? AND request_id = ?",
                    (user_id, request_id),
                ).fetchone()
                if previous and previous[0] != payload_hash:
                    raise web.HTTPConflict(text="Этот идентификатор уже использован для других лотов.")
                if not previous:
                    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    db.executemany(
                        """INSERT INTO lots
                           (seller_id, seller, title, category, price_cores, price_rnd, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        [(user_id, seller, lot["title"], lot["category"], lot["priceCores"],
                          lot["priceRnd"], created_at) for lot in lots],
                    )
                    db.execute("INSERT INTO publications VALUES (?, ?, ?)", (user_id, request_id, payload_hash))
                    db.execute("UPDATE market_state SET revision = revision + 1")
            elif request.method == "DELETE":
                lot_id = request.match_info.get("lot_id")
                can_moderate = role_for(db, user_id, owner_id) != "player"
                if lot_id:
                    row = db.execute("SELECT seller_id FROM lots WHERE id = ?", (lot_id,)).fetchone()
                    if row and row[0] != user_id and not can_moderate:
                        raise web.HTTPForbidden(text="Снять лот может его продавец или администратор.")
                    db.execute("DELETE FROM lots WHERE id = ?", (lot_id,))
                else:
                    if not can_moderate:
                        raise web.HTTPForbidden(text="Очистка рынка доступна администратору.")
                    db.execute("DELETE FROM lots")
                db.execute("UPDATE market_state SET revision = revision + 1")
            result = snapshot(db)
        return web.json_response(result)

    async def index(request):
        return web.FileResponse(ROOT / "miniapp" / "index.html")

    app = web.Application(middlewares=[errors_and_cors], client_max_size=64 * 1024)
    for method in ("GET", "POST", "DELETE", "OPTIONS"):
        app.router.add_route(method, "/api/market", market)
    app.router.add_route("DELETE", "/api/market/{lot_id:[0-9]+}", market)
    app.router.add_route("OPTIONS", "/api/market/{lot_id:[0-9]+}", market)
    add_admin_routes(app, database_path, owner_id, authenticate)
    if orders_dir is not None:
        add_art_order_routes(app, database_path, orders_dir, authenticate)
    app.router.add_get("/", index)
    if serve_static:
        app.router.add_static("/", ROOT / "miniapp")
    return app


if __name__ == "__main__":
    config = json.loads((ROOT / "admin_config.json").read_text(encoding="utf-8"))
    data_dir = os.environ.get("DATA_DIR")
    app = create_app(
        os.environ.get("MARKET_DB", str(ROOT / "market.sqlite3")),
        os.environ["VK_APP_SECRET"],
        os.environ["VK_APP_ID"],
        allowed_origins=os.environ.get("MARKET_ALLOWED_ORIGINS", "").split(),
        admin_ids=set(config["adminIds"]),
        owner_id=config["superAdminId"],
        legacy_clan_settings=Path(data_dir) / "clan_settings.json" if data_dir else None,
    )
    web.run_app(app, host=os.environ.get("MARKET_HOST", "127.0.0.1"), port=int(os.environ.get("MARKET_PORT", "8088")))
