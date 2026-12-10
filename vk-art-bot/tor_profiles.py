"""Parse ToR status cards without depending on a particular heading emoji."""

import re
import json
from datetime import datetime
from urllib.parse import urlsplit


def preserve_message_format(message, raw):
    """Keep link metadata which vkbottle's typed models omit."""
    if not isinstance(raw, dict):
        return
    message.__dict__["format_data"] = raw.get("format_data")
    for child, raw_child in zip(getattr(message, "fwd_messages", None) or [], raw.get("fwd_messages") or []):
        preserve_message_format(child, raw_child)
    reply = getattr(message, "reply_message", None)
    if reply is not None:
        preserve_message_format(reply, raw.get("reply_message"))


def formatted_nick_owner(text, nickname, format_data):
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
        if re.fullmatch(r"(?:статус|профиль(?:\s+ToR)?)\s*:?", clean, re.I):
            awaiting_nick = True
        start += len(line)
    if nick_start is None:
        return None
    owners = set()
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
            label = utf16[offset * 2:(offset + length) * 2].decode("utf-16-le").strip()
            target = urlsplit(item.get("url", ""))
            match = re.fullmatch(r"/id([1-9]\d*)/?", target.path)
            if label == nickname and target.scheme in {"http", "https"} and target.netloc.lower() in {"vk.com", "vk.ru", "m.vk.com", "m.vk.ru"} and match:
                owners.add(int(match.group(1)))
        except (ValueError, TypeError, UnicodeError, AttributeError):
            continue
    return next(iter(owners)) if len(owners) == 1 else None

def strip_decoration(value: str) -> str:
    return re.sub(r"^[\W_]+", "", value, flags=re.UNICODE).strip()


def parse_profile(text: str, format_data=None):
    lines = [line.strip() for line in (text or "").replace("\u200b", "").splitlines() if line.strip()]
    heading = next((index for index, line in enumerate(lines)
                    if re.fullmatch(r"(?:статус|профиль(?:\s+ToR)?)\s*:?", strip_decoration(line), re.I)), None)
    if heading is None or heading + 1 >= len(lines):
        return None
    nick_line = strip_decoration(lines[heading + 1])
    # Preserve the '[' or '@' of a VK mention while removing heading decoration.
    raw_nick = re.sub(r"^[^\w\[@]+", "", lines[heading + 1]).strip()
    link = re.fullmatch(r"\[(?:id|https?://(?:m\.)?vk\.(?:com|ru)/id)(\d+)\|([^\]]+)\]", raw_nick, re.I)
    at_link = re.fullmatch(r"@id(\d+)\s*\(([^)]+)\)", raw_nick, re.I)
    owner_link = link or at_link
    nickname = owner_link.group(2).strip() if owner_link else re.split(r"\s+[•·]\s+", nick_line, maxsplit=1)[0].strip()
    if not nickname or re.match(r"(?:Уровень|Характеристики|Ресурсы)\s*:", nickname, re.I):
        return None
    guild = re.search(r"(?:^|\n)\s*([^\n|]+?)\s*\|\s*Ур(?:овень)?\.?\s*\d+\s*\|\s*([^\n|]+)", text, re.I)
    if not guild and not re.search(r"Уровень\s*:\s*\d+", text, re.I):
        return None
    owner_id = int(owner_link.group(1)) if owner_link else formatted_nick_owner(text, nickname, format_data)
    if not owner_id:
        explicit_id = re.search(r"(?:^|\n)\s*(?:VK\s*)?ID\s*:\s*(\d+)\s*(?:$|\n)", text, re.I)
        if explicit_id:
            owner_id = int(explicit_id.group(1))
    return {
        "nickname": nickname,
        "user_id": owner_id,
        "guild": strip_decoration(guild.group(1)) if guild else "Без гильдии",
        "rank": strip_decoration(guild.group(2)) if guild else "Без звания",
    }


def profile_owner(profile, source):
    """Use only the player link or metadata belonging to the original ToR message."""
    if profile["user_id"]:
        return profile["user_id"]
    reply = getattr(source, "reply_message", None)
    if reply and getattr(reply, "from_id", 0) > 0:
        command = (getattr(reply, "text", "") or "").strip().lower()
        if command in {"статус", "/статус", "профиль", "/профиль"}:
            return reply.from_id
    peer_id = getattr(source, "peer_id", None)
    if peer_id and 0 < peer_id < 2_000_000_000:
        return peer_id
    return None


def fresh_profile(source, now: float, max_age: int = 86400) -> bool:
    date = getattr(source, "date", None)
    if isinstance(date, datetime):
        date = date.timestamp()
    return isinstance(date, (int, float)) and -300 <= now - date <= max_age
