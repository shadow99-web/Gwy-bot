import random
import re
from datetime import datetime
from typing import Optional

import discord
from discord.ext import commands

import config
import emoji as E

rng = random.SystemRandom()


class NotGiveawayManager(commands.CheckFailure):
    pass


# ── embeds ─────────────────────────────────────────────────────
def ok(text: str) -> discord.Embed:
    return discord.Embed(description=f"{E.SUCCESS} {text}", color=0x57F287)


def err(text: str) -> discord.Embed:
    return discord.Embed(description=f"{E.ERROR} {text}", color=0xED4245)


def warn(text: str) -> discord.Embed:
    return discord.Embed(description=f"{E.WARNING} {text}", color=0xFEE75C)


def info(text: str, title: Optional[str] = None) -> discord.Embed:
    return discord.Embed(title=title, description=text, color=config.DEFAULT_COLOR)


def paginate(lines: list[str], *, per_page: int, title: str, color: int = config.DEFAULT_COLOR) -> list[discord.Embed]:
    return [
        discord.Embed(title=title, description="\n".join(lines[i:i + per_page]), color=color)
        for i in range(0, len(lines), per_page)
    ]


# ── time ───────────────────────────────────────────────────────
_DUR_RE = re.compile(r"(\d+)([smhdw])")
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_duration(text: str) -> int:
    """'1d12h30m' -> seconds. Raises ValueError if invalid."""
    text = text.strip().lower().replace(" ", "")
    if not text:
        raise ValueError("empty duration")
    pos = total = 0
    for m in _DUR_RE.finditer(text):
        if m.start() != pos:
            raise ValueError("invalid duration")
        total += int(m.group(1)) * _UNITS[m.group(2)]
        pos = m.end()
    if pos != len(text) or total <= 0:
        raise ValueError("invalid duration")
    return total


def format_duration(seconds: float) -> str:
    seconds = int(seconds)
    parts = []
    for name, size in (("w", 604800), ("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        if seconds >= size:
            parts.append(f"{seconds // size}{name}")
            seconds %= size
    return " ".join(parts[:3]) or "0s"


def ts(value, style: str = "R") -> str:
    if isinstance(value, datetime):
        value = value.timestamp()
    return f"<t:{int(value)}:{style}>"


# ── parsing ────────────────────────────────────────────────────
def parse_ref(text: str) -> Optional[int]:
    """Accepts a giveaway ID, message ID or message link."""
    text = text.strip().lstrip("#")
    m = re.search(r"/channels/\d+/\d+/(\d+)", text)
    if m:
        return int(m.group(1))
    return int(text) if text.isdigit() else None


def resolve_role(guild: discord.Guild, text: str) -> Optional[discord.Role]:
    text = text.strip()
    m = re.fullmatch(r"<@&(\d+)>|(\d+)", text)
    if m:
        return guild.get_role(int(m.group(1) or m.group(2)))
    name = text.lstrip("@").lower()
    return discord.utils.find(lambda r: r.name.lower() == name, guild.roles)


_QUOTES = "\"'“”‘’` "


def parse_bonus(guild: discord.Guild, text: str) -> dict[int, int]:
    """'@Booster=3, VIP=2' -> {role_id: extra_entries}."""
    out: dict[int, int] = {}
    for part in re.split(r"[,\n]+", text):
        part = part.strip(_QUOTES)
        if not part:
            continue
        if "=" not in part:
            raise ValueError(f"`{part}` – use the format `@Role=3`.")
        role_txt, amount = part.rsplit("=", 1)
        role_txt, amount = role_txt.strip(_QUOTES), amount.strip(_QUOTES)
        role = resolve_role(guild, role_txt)
        if role is None:
            raise ValueError(f"Role not found: `{role_txt}`. Mention the role (@Role) or use its ID.")
        if not amount.isdigit():
            if "--" in amount:
                raise ValueError("Put a **space** before `--prize` (and before every other option).")
            raise ValueError("Bonus entries must be a number, e.g. `@Role=3`.")
        if not 1 <= int(amount) <= 100:
            raise ValueError(f"Bonus for {role.name} must be between 1 and 100.")
        out[role.id] = int(amount)
    return out


def weighted_order(items: list[tuple[int, float]]) -> list[int]:
    """Weighted random permutation (Efraimidis–Spirakis)."""
    keyed = [(rng.random() ** (1.0 / w), uid) for uid, w in items]
    keyed.sort(reverse=True)
    return [uid for _, uid in keyed]


# ── permission check ───────────────────────────────────────────
def giveaway_manager():
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        perms = ctx.author.guild_permissions
        if perms.administrator or perms.manage_guild:
            return True
        rid = (await ctx.bot.db.get_settings(ctx.guild.id))["manager_role_id"]
        if rid and any(r.id == rid for r in ctx.author.roles):
            return True
        raise NotGiveawayManager()

    return commands.check(predicate)
