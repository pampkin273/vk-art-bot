"""Parse ToR status cards without depending on a particular heading emoji."""

import re
from datetime import datetime


def strip_decoration(value: str) -> str:
    return re.sub(r"^[\W_]+", "", value, flags=re.UNICODE).strip()


def parse_profile(text: str):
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
    nickname = owner_link.group(2).strip() if owner_link else nick_line
    if not nickname or re.match(r"(?:Уровень|Характеристики|Ресурсы)\s*:", nickname, re.I):
        return None
    guild = re.search(r"(?:^|\n)\s*([^\n|]+?)\s*\|\s*Ур(?:овень)?\.?\s*\d+\s*\|\s*([^\n|]+)", text, re.I)
    if not guild and not re.search(r"Уровень\s*:\s*\d+", text, re.I):
        return None
    owner_id = int(owner_link.group(1)) if owner_link else None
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
