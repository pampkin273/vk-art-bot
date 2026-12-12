"""Parse ToR status cards without depending on a particular heading emoji."""

import json
import re
from datetime import datetime
from urllib.parse import urlsplit

VK_PROFILE_HOSTS = {"vk.com", "vk.ru", "m.vk.com", "m.vk.ru"}
EFFECT_SUFFIX = re.compile(r"\s+[•·]\s+.+$")
PROFILE_HEADING = re.compile(r"(?:статус|профиль(?:\s+ToR)?)\s*:?", re.I)
MESSAGE_FORMAT_FIELDS = ("conversation_message_id", "from_id", "date", "update_time", "text")


def preserve_message_format(message, raw, previous=None):
    """Keep link metadata which vkbottle's typed models omit."""
    if not isinstance(raw, dict):
        return
    format_data = raw.get("format_data")
    if "format_data" not in raw and previous is not None and message.conversation_message_id is not None:
        if all(getattr(message, field, None) == getattr(previous, field, None) for field in MESSAGE_FORMAT_FIELDS):
            format_data = getattr(previous, "format_data", None)
    message.__dict__["format_data"] = format_data
    old_forwards = getattr(previous, "fwd_messages", None) or []
    for index, (child, raw_child) in enumerate(zip(
        getattr(message, "fwd_messages", None) or [], raw.get("fwd_messages") or [],
    )):
        old_child = old_forwards[index] if index < len(old_forwards) else None
        preserve_message_format(child, raw_child, old_child)
    reply = getattr(message, "reply_message", None)
    if reply is not None:
        preserve_message_format(reply, raw.get("reply_message"), getattr(previous, "reply_message", None))


def formatted_nick_link(text, format_data):
    if isinstance(format_data, str):
        try:
            format_data = json.loads(format_data)
        except (ValueError, TypeError):
            return None
    if not isinstance(format_data, dict):
        return None
    # VK offsets count UTF-16 code units, including two units for most emoji.
    lines = text.splitlines(keepends=True)
    start = 0
    nick_start = nick_end = None
    awaiting_nick = False
    for line in lines:
        clean = strip_decoration(line.strip())
        if awaiting_nick and line.strip():
            nick_start, nick_end = start, start + len(line.rstrip("\r\n"))
            break
        if PROFILE_HEADING.fullmatch(clean):
            awaiting_nick = True
        start += len(line)
    if nick_start is None:
        return None
    links = set()
    items = format_data.get("items")
    if not isinstance(items, list):
        return None
    utf16 = text.encode("utf-16-le")
    lower = len(text[:nick_start].encode("utf-16-le")) // 2
    upper = len(text[:nick_end].encode("utf-16-le")) // 2
    for item in items[:100]:
        if not isinstance(item, dict) or item.get("type") != "url":
            continue
        offset, length = item.get("offset"), item.get("length")
        if type(offset) is not int or type(length) is not int or length <= 0 or not lower <= offset < offset + length <= upper:
            continue
        try:
            before = utf16[lower * 2:offset * 2].decode("utf-16-le")
            if strip_decoration(before):
                continue
            label = utf16[offset * 2:(offset + length) * 2].decode("utf-16-le").replace("\u200b", "").strip()
            after = utf16[(offset + length) * 2:upper * 2].decode("utf-16-le").replace("\u200b", "")
            if after.strip() and not EFFECT_SUFFIX.fullmatch(after.rstrip()):
                continue
            target = urlsplit(item.get("url", ""))
            match = re.fullmatch(r"/id([1-9][0-9]{0,18})/?", target.path)
            if (
                label and match and target.scheme in {"http", "https"}
                and target.netloc.lower() in VK_PROFILE_HOSTS
            ):
                links.add((int(match.group(1)), label))
        except (ValueError, TypeError, UnicodeError, AttributeError):
            continue
    return next(iter(links)) if len(links) == 1 else None

def strip_decoration(value: str) -> str:
    return re.sub(r"^[\W_]+", "", value, flags=re.UNICODE).strip()


def parse_profile(text: str, format_data=None):
    lines = [line.strip() for line in (text or "").replace("\u200b", "").splitlines() if line.strip()]
    heading = next((index for index, line in enumerate(lines)
                    if PROFILE_HEADING.fullmatch(strip_decoration(line))), None)
    if heading is None or heading + 1 >= len(lines):
        return None
    nick_line = lines[heading + 1]
    # Preserve the '[' or '@' of a VK mention while removing heading decoration.
    raw_nick = re.sub(r"^[^\w\[@]+", "", nick_line).strip()
    link = re.fullmatch(
        r"\[(?:id|https?://(?:m\.)?vk\.(?:com|ru)/id)([1-9][0-9]{0,18})\|([^\]]+)\](?:\s+[•·]\s+.+)?",
        raw_nick, re.I,
    )
    at_link = re.fullmatch(r"@id([1-9][0-9]{0,18})\s*\(([^)]+)\)(?:\s+[•·]\s+.+)?", raw_nick, re.I)
    owner_link = link or at_link
    if owner_link:
        owner_id, nickname = int(owner_link.group(1)), owner_link.group(2).strip()
    else:
        formatted_link = formatted_nick_link(text, format_data)
        owner_id, nickname = formatted_link or (None, strip_decoration(EFFECT_SUFFIX.sub("", nick_line)))
    if not nickname or re.match(r"(?:Уровень|Характеристики|Ресурсы)\s*:", nickname, re.I):
        return None
    guild = re.search(r"(?:^|\n)\s*([^\n|]+?)\s*\|\s*Ур(?:овень)?\.?\s*\d+\s*\|\s*([^\n|]+)", text, re.I)
    if not guild and not re.search(r"Уровень\s*:\s*\d+", text, re.I):
        return None
    return {
        "nickname": nickname,
        "user_id": owner_id,
        "guild": strip_decoration(guild.group(1)) if guild else "Без гильдии",
        "rank": strip_decoration(guild.group(2)) if guild else "Без звания",
    }


def fresh_profile(source, now: float, max_age: int = 86400) -> bool:
    date = getattr(source, "date", None)
    if isinstance(date, datetime):
        date = date.timestamp()
    return isinstance(date, (int, float)) and -300 <= now - date <= max_age


def normalize_guild_name(guild_name: str) -> str:
    normalized = (guild_name or "").strip().lower().replace("ё", "е")
    for apostrophe in ("'", "’", "‘", "ʼ", "`", "´"):
        normalized = normalized.replace(apostrophe, "")
    return "".join(character for character in normalized if character.isalnum())


def get_customer_tariff(guild_name: str | None) -> dict:
    """
    Определяет тариф и условия заказа арта по названию гильдии:
    - Dha't'elle: бесплатно
    - 7-я рота (Седьмая рота): бесплатно
    - Союзники (Zащитники, Красное&белое, Донные Падальщики, Zакат/Закат): скидка 50% (250 ₽)
    - Враги / Карпы (Carpe Diem, CarpeDiem Academ): заблокировано
    - Нейтралы: стандартная цена (500 ₽)
    """
    if not guild_name:
        return {
            "type": "standard",
            "price": 500,
            "label": "Нейтрал (стандартная цена: 500 ₽)",
            "blocked": False,
        }

    norm = normalize_guild_name(guild_name)
    norm_rus = norm.replace("z", "з")

    # 100% бесплатные гильдии (наш клан Dha't'elle и братская 7-я рота)
    if norm == "dhatelle" or norm_rus in {"7ярота", "7рота", "седьмаярота"}:
        label = "Соклановец Dha't'elle (Бесплатно)" if norm == "dhatelle" else "Братская гильдия 7-я рота (Бесплатно)"
        return {
            "type": "free",
            "price": 0,
            "label": label,
            "blocked": False,
        }

    # Союзники со скидкой 50% (250 ₽)
    ally_keys = ("защитники", "красноебелое", "донныепадальщики", "закат")
    if any(ally_key in norm_rus for ally_key in ally_keys):
        return {
            "type": "ally",
            "price": 250,
            "label": "Союзник (скидка 50%: 250 ₽)",
            "blocked": False,
        }

    carp_keys = ("carpediem", "carpediemacadem")
    if any(carp_key in norm for carp_key in carp_keys):
        return {
            "type": "enemy",
            "price": 0,
            "label": "Враг (Carpe Diem)",
            "blocked": True,
        }

    return {
        "type": "standard",
        "price": 500,
        "label": "Нейтрал (стандартная цена: 500 ₽)",
        "blocked": False,
    }
