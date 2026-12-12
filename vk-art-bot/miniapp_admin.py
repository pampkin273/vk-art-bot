"""Server-owned Mini App roles, storefront entitlements, and moderation."""

import json
import logging
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from uuid import UUID

from aiohttp import web


MAX_VK_ID = 2**53 - 1
DEFAULT_TARIFF = (27000, 1000, 30)
DAY_SECONDS = 86400
MAX_EXPIRY = 253402300799  # 9999-12-31 UTC


def valid_id(value):
    return type(value) is int and 0 < value <= MAX_VK_ID


def role_for(db, user_id, owner_id):
    if user_id == owner_id:
        return "owner"
    if db.execute("SELECT 1 FROM miniapp_admins WHERE user_id = ?", (user_id,)).fetchone():
        return "admin"
    return "player"


def read_legacy_settings(path):
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("store_subscriptions", {}), dict):
        raise ValueError("Invalid legacy Mini App state in clan_settings.json")
    return data


def initialize_admin_database(path, owner_id, admin_ids, legacy_path=None):
    if not valid_id(owner_id) or any(not valid_id(user_id) for user_id in admin_ids):
        raise ValueError("Invalid Mini App administrator IDs")
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS miniapp_admins (user_id INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS storefront_tariff (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                cores_price INTEGER NOT NULL,
                rnd_price INTEGER NOT NULL,
                rent_days INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS storefront_subscriptions (
                user_id INTEGER PRIMARY KEY,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS storefront_actions (
                actor_id INTEGER NOT NULL,
                request_id TEXT NOT NULL,
                target_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                recorded_at INTEGER NOT NULL,
                expires_at INTEGER,
                PRIMARY KEY (actor_id, request_id)
            );
            CREATE TABLE IF NOT EXISTS oracle_proposals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                author_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending'
            );
            CREATE TABLE IF NOT EXISTS miniapp_migrations (name TEXT PRIMARY KEY);
        """)
        db.execute("BEGIN IMMEDIATE")
        migration = "server-admin-v1"
        if db.execute("SELECT 1 FROM miniapp_migrations WHERE name = ?", (migration,)).fetchone():
            return
        legacy = read_legacy_settings(legacy_path)
        db.executemany("INSERT OR IGNORE INTO miniapp_admins VALUES (?)",
                       [(uid,) for uid in admin_ids if uid != owner_id])
        tariff = []
        for field, bounds, default in zip(
            ("cores_price", "rnd_price", "rent_days"),
            ((100, 2**31 - 1), (10, 2**31 - 1), (1, 365)),
            DEFAULT_TARIFF,
        ):
            value = legacy.get(field)
            tariff.append(value if type(value) is int and bounds[0] <= value <= bounds[1] else default)
        db.execute("INSERT INTO storefront_tariff VALUES (1, ?, ?, ?)", tariff)
        now = int(time.time())
        for key, subscription in legacy.get("store_subscriptions", {}).items():
            uid = int(key) if key.isascii() and key.isdecimal() and len(key) <= 16 else 0
            expiry = subscription.get("expires_at") if isinstance(subscription, dict) else None
            if not valid_id(uid) or type(expiry) is not int or not 0 <= expiry <= MAX_EXPIRY:
                logging.warning("Skipped malformed legacy storefront subscription")
                continue
            if uid != owner_id and expiry > now:
                db.execute("INSERT OR IGNORE INTO storefront_subscriptions VALUES (?, ?)", (uid, expiry))
        db.execute("INSERT INTO miniapp_migrations VALUES (?)", (migration,))


def storefront_snapshot(db, owner_id):
    cores, rnd, days = db.execute(
        "SELECT cores_price, rnd_price, rent_days FROM storefront_tariff WHERE id = 1"
    ).fetchone()
    subscriptions = [{"userId": owner_id, "expiresAt": None}]
    subscriptions.extend({"userId": uid, "expiresAt": expiry * 1000} for uid, expiry in db.execute(
        "SELECT user_id, expires_at FROM storefront_subscriptions WHERE expires_at > ? ORDER BY user_id",
        (int(time.time()),),
    ))
    contacts = [owner_id, *(uid for (uid,) in db.execute("SELECT user_id FROM miniapp_admins ORDER BY user_id"))]
    return {"tariff": {"coresPrice": cores, "rndPrice": rnd, "rentDays": days},
            "subscriptions": subscriptions, "contactIds": contacts}


def admin_snapshot(db, owner_id):
    return {
        "ownerId": owner_id,
        "proposals": [
            {"id": pid, "author": author, "text": text,
             "date": datetime.fromtimestamp(created, timezone.utc).date().isoformat()}
            for pid, author, text, created in db.execute(
                "SELECT id, author, text, created_at FROM oracle_proposals WHERE state = 'pending' ORDER BY id DESC"
            )
        ],
        **storefront_snapshot(db, owner_id),
    }


def update_subscription(db, owner_id, actor_id, data):
    target_id = data.get("userId")
    action = data.get("action")
    try:
        request_id = str(UUID(data["requestId"]))
    except (TypeError, KeyError, ValueError, AttributeError):
        raise web.HTTPBadRequest(text="Некорректный идентификатор действия.")
    if not valid_id(target_id) or action not in ("grant", "revoke"):
        raise web.HTTPBadRequest(text="Укажите VK-ID игрока и действие.")
    if target_id == owner_id:
        raise web.HTTPForbidden(text="Бессрочная лавка владельца управляется настройками проекта.")
    previous = db.execute(
        "SELECT target_id, action FROM storefront_actions WHERE actor_id = ? AND request_id = ?",
        (actor_id, request_id),
    ).fetchone()
    if previous:
        if previous != (target_id, action):
            raise web.HTTPConflict(text="Этот идентификатор уже использован для другого действия.")
        return
    now = int(time.time())
    expires_at = None
    if action == "grant":
        (days,) = db.execute("SELECT rent_days FROM storefront_tariff WHERE id = 1").fetchone()
        existing = db.execute("SELECT expires_at FROM storefront_subscriptions WHERE user_id = ?", (target_id,)).fetchone()
        current_expiry = existing[0] if existing else 0
        expires_at = max(current_expiry, now) + days * DAY_SECONDS
        if expires_at > MAX_EXPIRY:
            raise web.HTTPBadRequest(text="Срок этой лавки достиг предельной даты.")
        db.execute(
            """INSERT INTO storefront_subscriptions VALUES (?, ?)
               ON CONFLICT(user_id) DO UPDATE SET expires_at = excluded.expires_at""",
            (target_id, expires_at),
        )
    else:
        db.execute("DELETE FROM storefront_subscriptions WHERE user_id = ?", (target_id,))
    db.execute("INSERT INTO storefront_actions VALUES (?, ?, ?, ?, ?, ?)",
               (actor_id, request_id, target_id, action, now, expires_at))


async def json_object(request):
    try:
        data = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="Не удалось прочитать данные запроса.")
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text="Ожидается объект JSON.")
    return data


def add_admin_routes(app, path, owner_id, authenticate):
    async def public_storefronts(request):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN")
            state = storefront_snapshot(db, owner_id)
        return web.json_response(state["subscriptions"] if request.path == "/store_subscriptions.json" else state)

    async def viewer(request):
        user_id = authenticate(request)
        with closing(sqlite3.connect(path)) as db:
            return web.json_response({"userId": user_id, "role": role_for(db, user_id, owner_id)})

    async def admin_panel(request):
        user_id = authenticate(request)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN")
            if role_for(db, user_id, owner_id) == "player":
                raise web.HTTPForbidden(text="Доступно администраторам Mini App.")
            return web.json_response(admin_snapshot(db, owner_id))

    async def admin_write(request):
        user_id = authenticate(request)
        data = await json_object(request)
        operation = request.match_info["operation"]
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            role = role_for(db, user_id, owner_id)
            if role == "player" or (operation in {"roles", "tariff"} and role != "owner"):
                raise web.HTTPForbidden(text="Недостаточно прав для этого действия.")
            if operation == "roles":
                target = data.get("userId")
                enabled = data.get("enabled")
                if not valid_id(target) or type(enabled) is not bool:
                    raise web.HTTPBadRequest(text="Укажите числовой VK-ID администратора.")
                if target == owner_id:
                    raise web.HTTPForbidden(text="Права владельца защищены.")
                if enabled:
                    db.execute("INSERT OR IGNORE INTO miniapp_admins VALUES (?)", (target,))
                else:
                    db.execute("DELETE FROM miniapp_admins WHERE user_id = ?", (target,))
            elif operation == "tariff":
                tariff = (data.get("coresPrice"), data.get("rndPrice"), data.get("rentDays"))
                if not all(type(v) is int and low <= v <= high for v, (low, high) in zip(
                    tariff, ((100, 2**31 - 1), (10, 2**31 - 1), (1, 365)),
                )):
                    raise web.HTTPBadRequest(text="Проверьте цены и срок аренды от 1 до 365 дней.")
                db.execute("UPDATE storefront_tariff SET cores_price=?, rnd_price=?, rent_days=? WHERE id=1", tariff)
            elif operation == "storefronts":
                update_subscription(db, owner_id, user_id, data)
            elif operation == "expired":
                removed = db.execute("DELETE FROM storefront_subscriptions WHERE expires_at <= ?", (int(time.time()),))
                return web.json_response({"removed": removed.rowcount})
            else:
                action = data.get("action")
                if action == "clear":
                    db.execute("UPDATE oracle_proposals SET state = 'rejected' WHERE state = 'pending'")
                elif action in ("accepted", "rejected") and valid_id(data.get("proposalId")):
                    db.execute("UPDATE oracle_proposals SET state = ? WHERE state = 'pending' AND id = ?",
                               (action, data["proposalId"]))
                else:
                    raise web.HTTPBadRequest(text="Некорректное действие модерации.")
            return web.json_response(admin_snapshot(db, owner_id))

    async def oracle(request):
        if request.method == "POST":
            user_id = authenticate(request)
            data = await json_object(request)
            author, text = data.get("author"), data.get("text")
            if not isinstance(author, str) or not isinstance(text, str) or len(author) > 80 or not 8 <= len(text.strip()) <= 500:
                raise web.HTTPBadRequest(text="Проверьте имя и текст знамения от 8 до 500 символов.")
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("INSERT INTO oracle_proposals(author_id, author, text, created_at) VALUES (?, ?, ?, ?)",
                           (user_id, author.strip() or f"Игрок #{user_id}", text.strip(), int(time.time())))
            return web.json_response({"ok": True}, status=201)
        with closing(sqlite3.connect(path)) as db:
            phrases = [text for (text,) in db.execute(
                "SELECT DISTINCT text FROM oracle_proposals WHERE state = 'accepted' ORDER BY text"
            )]
        return web.json_response({"phrases": phrases})

    async def preflight(request):
        return web.Response(status=204)

    app.router.add_get("/api/storefronts", public_storefronts)
    app.router.add_get("/store_subscriptions.json", public_storefronts)
    app.router.add_get("/api/viewer", viewer)
    app.router.add_get("/api/admin", admin_panel)
    app.router.add_post("/api/admin/{operation:roles|tariff|storefronts|expired|oracle}", admin_write)
    app.router.add_get("/api/oracle", oracle)
    app.router.add_post("/api/oracle", oracle)
    for route in ("/api/viewer", "/api/admin", "/api/admin/{operation:roles|tariff|storefronts|expired|oracle}", "/api/oracle"):
        app.router.add_route("OPTIONS", route, preflight)
