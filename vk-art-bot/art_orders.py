"""Durable Mini App submissions. The existing VK bot owns the order records."""

import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4

from aiohttp import web

from tor_profiles import get_customer_tariff


ART_OPTIONS = {
    "race": {"Человек", "Эльф/Дроу", "Орк/Гоблин", "Фурри/Зверь", "Демон/Тифлинг",
             "Нежить/Лич", "Ангел/Небожитель", "Драконид/Ящер", "Гном/Дварф", "Киборг/Механоид"},
    "gender": {"Мужской", "Женский", "Неважно"},
    "style": {"Аниме", "Реализм", "Мультяшный", "Пиксель-арт"},
    "mood": {"Мрачное/Дарк", "Яркое/Неон", "Пастельное"},
}

ORDER_STATUS_LABELS = {
    "queued": "Отправляем художникам",
    "dispatching": "Отправляем художникам",
    "waiting": "Ожидает художника",
    "in_progress": "В работе",
    "awaiting_result": "Ожидает фото",
    "delivered": "Результат отправлен",
    "failed": "Отправку не подтвердили",
}


def art_order_status(order):
    status = order.get("status")
    if status == "completed":
        return "delivered" if order.get("result_sent") else "awaiting_result"
    return status


def read_records(path):
    try:
        records = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(records, dict):
        raise ValueError(f"Invalid record format: {path.name}")
    return records


def initialize_art_orders(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS art_submissions (
                order_id TEXT PRIMARY KEY,
                customer_id INTEGER NOT NULL,
                request_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                next_attempt INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                state TEXT NOT NULL DEFAULT 'queued',
                error TEXT,
                UNIQUE (customer_id, request_id)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS art_queue_due ON art_submissions(state, next_attempt)")


def due_art_orders(path):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(
            """SELECT * FROM art_submissions WHERE state = 'queued' AND next_attempt <= ?
               ORDER BY next_attempt, rowid LIMIT 8""",
            (int(time.time()),),
        ).fetchall()


def record_art_attempt(path, job, *, sent=False, retry=False, error=None):
    if sent:
        state, delay = "sent", 0
    elif retry and job["attempts"] < 4:
        state, delay = "queued", 30
    else:
        state, delay = "failed", 0
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            """UPDATE art_submissions SET state = ?, attempts = attempts + 1, next_attempt = ?,
               error = ?, payload = CASE WHEN ? = 'sent' THEN '{}' ELSE payload END
               WHERE order_id = ? AND state = 'queued'""",
            (state, int(time.time()) + delay, error, state, job["order_id"]),
        )


def validate_art_order(data):
    try:
        request_id = str(UUID(data["requestId"]))
    except (KeyError, AttributeError, ValueError, TypeError):
        raise web.HTTPBadRequest(text="Некорректный идентификатор заявки.")
    fields = {}
    for key, choices in ART_OPTIONS.items():
        value = data.get(key)
        if not isinstance(value, str) or value not in choices:
            raise web.HTTPBadRequest(text="Проверьте выбранные параметры персонажа.")
        fields[key] = value
    description = data.get("description")
    if not isinstance(description, str) or not 50 <= len(description.strip()) <= 1000:
        raise web.HTTPBadRequest(text="Описание должно содержать от 50 до 1000 символов.")
    links = data.get("referenceLinks", [])
    if not isinstance(links, list) or len(links) > 3:
        raise web.HTTPBadRequest(text="Можно добавить до трёх ссылок на фото VK.")
    normalized = []
    for link in links:
        match = re.fullmatch(r"https://(?:m\.)?vk\.(?:ru|com)/(photo-?[1-9][0-9]{0,18}_[1-9][0-9]{0,18})/?",
                             link.strip(), re.I) if isinstance(link, str) and len(link) <= 120 else None
        if not match:
            raise web.HTTPBadRequest(text="Добавьте прямую ссылку на фото VK вида https://vk.ru/photo123_456.")
        normalized.append("https://vk.ru/" + match.group(1).lower())
    return request_id, {**fields, "description": description.strip(), "reference_links": list(dict.fromkeys(normalized))}


def order_summary(order_id, order):
    status = art_order_status(order)
    return {
        "orderId": order_id, "status": status, "label": ORDER_STATUS_LABELS.get(status, "Статус уточняется"),
        "race": order.get("race"), "style": order.get("style"), "createdAt": order.get("created_at"),
    }


def user_order_records(order_path, db, customer_id):
    jobs = db.execute(
        """SELECT order_id, state, payload, created_at, error FROM art_submissions
           WHERE customer_id = ? AND state != 'sent' ORDER BY created_at DESC LIMIT 100""",
        (customer_id,),
    ).fetchall()
    items = {
        key: order_summary(key, record)
        for key, record in read_records(order_path).items()
        if isinstance(record, dict) and record.get("customer_id") == customer_id
    }
    for job in jobs:
        order_id, state, payload, created_at, error = job
        existing = items.get(order_id)
        if existing and existing["status"] != "dispatching":
            continue
        summary = order_summary(order_id, {**json.loads(payload), "status": state, "created_at": created_at})
        if error and state == "failed":
            summary["error"] = error
        items[order_id] = summary
    return sorted(reversed(list(items.values())), key=lambda item: item["createdAt"] or 0, reverse=True)[:100]


def add_art_order_routes(app, path, data_dir, authenticate):
    initialize_art_orders(path)
    profile_path = Path(data_dir) / "customer_profiles.json"
    order_path = Path(data_dir) / "orders.json"

    def tariff_for(customer_id):
        profile = read_records(profile_path).get(str(customer_id))
        if not isinstance(profile, dict):
            return None
        tariff = get_customer_tariff(profile.get("guild"))
        if profile.get("payment_type") == "enemy":
            tariff["blocked"] = True
        return tariff

    async def art_orders(request):
        if request.method == "OPTIONS":
            return web.Response(status=204)
        customer_id = authenticate(request)
        if request.method == "GET":
            try:
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute("BEGIN")
                    records = user_order_records(order_path, db, customer_id)
                return web.json_response({"items": records, "tariff": tariff_for(customer_id)})
            except (OSError, ValueError):
                raise web.HTTPServiceUnavailable(text="История заказов временно недоступна.")
        try:
            data = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise web.HTTPBadRequest(text="Не удалось прочитать заявку.")
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text="Ожидается объект заявки.")
        request_id, order = validate_art_order(data)
        payload = json.dumps(order, ensure_ascii=False, sort_keys=True)
        payload_hash = hashlib.sha256(payload.encode()).hexdigest()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT order_id, payload_hash FROM art_submissions WHERE customer_id = ? AND request_id = ?",
                (customer_id, request_id),
            ).fetchone()
            if existing:
                if existing[1] != payload_hash:
                    raise web.HTTPConflict(text="Этот номер запроса уже использован для другой заявки.")
                return web.json_response({"orderId": existing[0]}, status=202)
            try:
                tariff = tariff_for(customer_id)
            except (OSError, ValueError):
                raise web.HTTPServiceUnavailable(text="Проверка профиля ToR временно недоступна.")
            if tariff is None:
                raise web.HTTPForbidden(text="Перешлите свежий статус ToR в ЛС боту и повторите отправку.")
            if tariff["blocked"]:
                raise web.HTTPForbidden(text="Для вашей гильдии заказы недоступны.")
            if db.execute(
                "SELECT COUNT(*) FROM art_submissions WHERE customer_id = ? AND created_at >= ?",
                (customer_id, int(time.time()) - 60),
            ).fetchone()[0] >= 5:
                raise web.HTTPTooManyRequests(text="Слишком много заявок. Попробуйте через минуту.")
            order_id = uuid4().hex
            now = int(time.time())
            db.execute(
                """INSERT INTO art_submissions(order_id, customer_id, request_id, payload, payload_hash, created_at, next_attempt)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (order_id, customer_id, request_id, payload, payload_hash, now, now),
            )
        return web.json_response({"orderId": order_id}, status=202)

    for method in ("GET", "POST", "OPTIONS"):
        app.router.add_route(method, "/api/orders", art_orders)
