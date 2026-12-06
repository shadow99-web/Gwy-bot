import logging
import time
from datetime import datetime, timezone
from typing import Optional

import discord

import config
import emoji as E
from database import Giveaway
from utils import rng, ts, weighted_order
from views import EnterView, ended_view, link_view

log = logging.getLogger("giveaway.manager")


class GiveawayManager:
    """All giveaway business logic: embeds, eligibility, drawing, ending, rerolling."""

    def __init__(self, bot):
        self.bot = bot
        self.dirty: set[int] = set()      # giveaways whose entry count needs refreshing
        self._ending: set[int] = set()    # guards against double-ending

    @property
    def db(self):
        return self.bot.db

    async def color(self, guild_id: int) -> discord.Color:
        s = await self.db.get_settings(guild_id)
        return discord.Color(s["embed_color"] if s["embed_color"] is not None else config.DEFAULT_COLOR)

    # ── embeds ─────────────────────────────────────────────────
    @staticmethod
    def requirement_lines(g: Giveaway) -> list[str]:
        r, lines = g.requirements, []
        if r.get("role_id"):
            lines.append(f"{E.ROLE} Must have <@&{r['role_id']}>")
        if r.get("age"):
            lines.append(f"{E.TIME} Account older than **{r['age']}** day(s)")
        if r.get("joined"):
            lines.append(f"{E.TIME} In the server for **{r['joined']}** day(s)")
        for rid, n in r.get("bonus", {}).items():
            lines.append(f"{E.BONUS} <@&{rid}> — **+{n}** entries")
        return lines

    def build_embed(self, g: Giveaway, entries: int, color: discord.Color) -> discord.Embed:
        lines = []
        if g.note:
            lines += [g.note, ""]
        end_dt = datetime.fromtimestamp(g.end_time, tz=timezone.utc)

        if g.status == "active":
            lines += [
                f"{E.TIME} **Ends:** {ts(g.end_time, 'R')} ({ts(g.end_time, 'f')})",
                f"{E.HOST} **Hosted by:** <@{g.host_id}>",
                f"{E.WINNER} **Winners:** {g.winner_count}",
                f"{E.PARTICIPANTS} **Entries:** {entries}",
            ]
            footer = f"Giveaway ID: {g.id} • Ends"
        elif g.status == "ended":
            winners = ", ".join(f"<@{u}>" for u in g.winners) or "No valid participants"
            lines += [
                f"{E.WINNER} **Winner(s):** {winners}",
                f"{E.HOST} **Hosted by:** <@{g.host_id}>",
                f"{E.PARTICIPANTS} **Entries:** {entries}",
                f"{E.TIME} **Ended:** {ts(g.end_time, 'R')}",
            ]
            footer = f"Giveaway ID: {g.id} • Ended"
        else:
            lines += [f"{E.ERROR} This giveaway was cancelled.", f"{E.HOST} **Hosted by:** <@{g.host_id}>"]
            footer = f"Giveaway ID: {g.id} • Cancelled"

        emb = discord.Embed(
            title=f"{E.GIVEAWAY} {g.prize}", description="\n".join(lines),
            color=color, timestamp=end_dt,
        )
        req = self.requirement_lines(g)
        if req and g.status == "active":
            emb.add_field(name=f"{E.REQUIREMENTS} Requirements", value="\n".join(req), inline=False)
        if g.image:
            emb.set_image(url=g.image)
        emb.set_footer(text=footer)
        return emb

    async def panel_embed(self, g: Giveaway) -> discord.Embed:
        entries = await self.db.count_entries(g.id)
        status = {"active": f"{E.SUCCESS} Active", "ended": f"{E.END} Ended", "cancelled": f"{E.ERROR} Cancelled"}[g.status]
        emb = discord.Embed(
            title=f"{E.SETTINGS} Manage giveaway #{g.id}",
            description=f"**{g.prize}**\n[Jump to giveaway]({g.jump_url})",
            color=await self.color(g.guild_id),
        )
        emb.add_field(name="Status", value=status)
        emb.add_field(name=f"{E.TIME} Ends", value=ts(g.end_time, "R"))
        emb.add_field(name=f"{E.WINNER} Winners", value=str(g.winner_count))
        emb.add_field(name=f"{E.PARTICIPANTS} Entries", value=str(entries))
        emb.add_field(name=f"{E.HOST} Host", value=f"<@{g.host_id}>")
        emb.add_field(name=f"{E.CHANNEL} Channel", value=f"<#{g.channel_id}>")
        if g.winners:
            emb.add_field(name="Winners so far", value=", ".join(f"<@{u}>" for u in g.winners)[:1000], inline=False)
        req = self.requirement_lines(g)
        if req:
            emb.add_field(name=f"{E.REQUIREMENTS} Requirements", value="\n".join(req), inline=False)
        return emb

    async def config_embed(self, guild: discord.Guild, s: dict) -> discord.Embed:
        mgr = f"<@&{s['manager_role_id']}>" if s["manager_role_id"] else "Not set (Manage Server only)"
        ping = f"<@&{s['ping_role_id']}>" if s["ping_role_id"] else "Not set"
        color = f"#{s['embed_color']:06X}" if s["embed_color"] is not None else "Default"
        emb = discord.Embed(title=f"{E.SETTINGS} Giveaway settings", color=await self.color(guild.id))
        emb.add_field(name=f"{E.ROLE} Manager role", value=mgr)
        emb.add_field(name=f"{E.PING} Ping role", value=ping)
        emb.add_field(name="Embed colour", value=color)
        emb.add_field(name="DM winners", value=f"{E.ON} On" if s["dm_winners"] else f"{E.OFF} Off")
        emb.add_field(name="Ping on start", value=f"{E.ON} On" if s["ping_on_start"] else f"{E.OFF} Off")
        emb.add_field(name=f"{E.BAN} Banned users", value=str(await self.db.count_bans(guild.id)))
        emb.add_field(name=f"{E.GIVEAWAY} Active giveaways", value=str(await self.db.count_active(guild.id)))
        return emb

    # ── eligibility ────────────────────────────────────────────
    async def check_entry(self, g: Giveaway, member: discord.Member) -> Optional[str]:
        """Return a human-readable reason if the member can't enter, else None."""
        if await self.db.is_banned(g.guild_id, member.id):
            return "You are banned from giveaways in this server."
        r = g.requirements
        rid = r.get("role_id")
        if rid and not any(role.id == rid for role in member.roles):
            return f"You need the <@&{rid}> role to enter."
        now = datetime.now(timezone.utc)
        if r.get("age") and (now - member.created_at).days < r["age"]:
            return f"Your account must be at least **{r['age']}** day(s) old."
        if r.get("joined") and member.joined_at and (now - member.joined_at).days < r["joined"]:
            return f"You must be in this server for at least **{r['joined']}** day(s)."
        return None

    @staticmethod
    def weight(g: Giveaway, member: discord.Member) -> int:
        bonus = {int(k): v for k, v in g.requirements.get("bonus", {}).items()}
        return 1 + sum(bonus.get(role.id, 0) for role in member.roles)

    # ── drawing ────────────────────────────────────────────────
    async def pick_winners(self, g: Giveaway, guild: discord.Guild, count: int,
                           exclude: frozenset | set = frozenset()) -> list[int]:
        uids = [u for u in await self.db.get_entries(g.id) if u not in exclude]
        if not uids:
            return []

        bonus = {int(k): v for k, v in g.requirements.get("bonus", {}).items()}
        if bonus:
            items = []
            for uid in uids:
                m = guild.get_member(uid)
                items.append((uid, 1 + sum(bonus.get(r.id, 0) for r in m.roles) if m else 1))
            order = weighted_order(items)
        else:
            order = uids[:]
            rng.shuffle(order)

        banned = await self.db.banned_ids(guild.id)
        required = g.requirements.get("role_id")
        winners: list[int] = []
        for uid in order:
            if len(winners) >= count:
                break
            if uid in banned:
                continue
            member = guild.get_member(uid)
            if member is None:
                try:
                    member = await guild.fetch_member(uid)
                except discord.HTTPException:
                    continue  # left the server
            if member.bot:
                continue
            if required and not any(r.id == required for r in member.roles):
                continue
            winners.append(uid)
        return winners

    # ── message helpers ────────────────────────────────────────
    async def _get_message(self, g: Giveaway):
        guild = self.bot.get_guild(g.guild_id)
        channel = guild.get_channel_or_thread(g.channel_id) if guild else None
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(g.channel_id)
            except discord.HTTPException:
                return None, None
        try:
            return channel, await channel.fetch_message(g.message_id)
        except discord.HTTPException:
            return channel, None

    async def refresh(self, g: Giveaway):
        """Re-render an active giveaway's embed (entry count, edits)."""
        _, msg = await self._get_message(g)
        if msg is None:
            return
        embed = self.build_embed(g, await self.db.count_entries(g.id), await self.color(g.guild_id))
        try:
            await msg.edit(embed=embed)
        except discord.HTTPException as e:
            log.warning("Could not refresh giveaway %s: %s", g.id, e)

    async def _finalize_message(self, g: Giveaway, announce: bool):
        channel, msg = await self._get_message(g)
        if msg is None:
            return None
        color = discord.Color.dark_grey() if g.status == "ended" else discord.Color.red()
        embed = self.build_embed(g, await self.db.count_entries(g.id), color)
        try:
            await msg.edit(embed=embed, view=ended_view(g.status))
        except discord.HTTPException as e:
            log.warning("Could not edit ended giveaway %s: %s", g.id, e)
        if not announce:
            return msg

        if g.winners:
            mentions = ", ".join(f"<@{u}>" for u in g.winners)
            content = f"{E.GIVEAWAY} Congratulations {mentions}! You won **{g.prize}**!"
        else:
            content = f"{E.WARNING} Not enough valid participants for **{g.prize}** — no winners."
        await self._announce(msg, channel, content, g)
        return msg

    async def _announce(self, msg: discord.Message, channel, content: str, g: Giveaway):
        mentions = discord.AllowedMentions(users=True, roles=False, everyone=False)
        try:
            await msg.reply(content, view=link_view(g.jump_url), allowed_mentions=mentions)
        except discord.HTTPException:
            try:
                await channel.send(content, view=link_view(g.jump_url), allowed_mentions=mentions)
            except discord.HTTPException as e:
                log.warning("Could not announce giveaway %s: %s", g.id, e)

    async def _dm_winners(self, g: Giveaway, uids: list[int]):
        settings = await self.db.get_settings(g.guild_id)
        if not settings["dm_winners"]:
            return
        guild = self.bot.get_guild(g.guild_id)
        for uid in uids:
            user = guild.get_member(uid) if guild else None
            if user is None:
                continue
            emb = discord.Embed(
                title=f"{E.GIVEAWAY} You won!",
                description=f"You won **{g.prize}** in **{guild.name}**!\nContact <@{g.host_id}> to claim it.",
                color=discord.Color.gold(),
            )
            try:
                await user.send(embed=emb, view=link_view(g.jump_url))
            except discord.HTTPException:
                pass

    # ── lifecycle ──────────────────────────────────────────────
    async def end_giveaway(self, g: Giveaway) -> Optional[list[int]]:
        """End a giveaway. Returns winners, or None if it was already ended/ending."""
        if g.id in self._ending:
            return None
        self._ending.add(g.id)
        try:
            fresh = await self.db.get_giveaway(g.id)
            if fresh is None or fresh.status != "active":
                return None
            guild = self.bot.get_guild(fresh.guild_id)
            winners = await self.pick_winners(fresh, guild, fresh.winner_count) if guild else []
            fresh.status, fresh.winners = "ended", winners
            fresh.end_time = min(fresh.end_time, time.time())
            await self.db.update_giveaway(fresh.id, status="ended", winners=winners, end_time=fresh.end_time)
            self.dirty.discard(fresh.id)
            if guild:
                await self._finalize_message(fresh, announce=True)
                await self._dm_winners(fresh, winners)
            return winners
        finally:
            self._ending.discard(g.id)

    async def reroll(self, g: Giveaway, count: int) -> list[int]:
        guild = self.bot.get_guild(g.guild_id)
        if guild is None or g.status != "ended":
            return []
        new = await self.pick_winners(g, guild, count, exclude=set(g.winners))
        if not new:
            return []
        g.winners = g.winners + new
        await self.db.update_giveaway(g.id, winners=g.winners)
        channel, msg = await self._get_message(g)
        if msg:
            mentions = ", ".join(f"<@{u}>" for u in new)
            await self._announce(msg, channel, f"{E.REROLL} New winner(s): {mentions}! You won **{g.prize}**!", g)
        await self._dm_winners(g, new)
        return new

    async def cancel(self, g: Giveaway):
        await self.db.update_giveaway(g.id, status="cancelled")
        g.status = "cancelled"
        self.dirty.discard(g.id)
        await self._finalize_message(g, announce=False)
