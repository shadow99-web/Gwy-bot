import asyncio
import logging
import os
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
import emoji as E
from utils import (err, format_duration, giveaway_manager, info, ok, paginate, parse_bonus,
                   parse_duration, parse_ref, ts, warn)
from views import EnterView, GiveawayPicker, ManageView, send_pages

log = logging.getLogger("giveaway.cog")


class GiveawayFlags(commands.FlagConverter, prefix="--", delimiter=" ", case_insensitive=True):
    prize: str = commands.flag(description="What you're giving away")
    role: Optional[discord.Role] = commands.flag(default=None, description="Role required to enter")
    bonus: Optional[str] = commands.flag(default=None, description='Bonus entries, e.g. "@Booster=3, VIP=2"')
    age: int = commands.flag(default=0, description="Minimum account age in days")
    joined: int = commands.flag(default=0, description="Minimum days in this server")
    channel: Optional[discord.TextChannel] = commands.flag(default=None, description="Channel to post in")
    note: Optional[str] = commands.flag(default=None, description="Extra text shown in the embed")
    image: Optional[str] = commands.flag(default=None, description="Image URL for the embed")


class Giveaways(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._tasks: set[asyncio.Task] = set()

    async def cog_load(self):
        self.bot.add_view(EnterView(self.bot))  # make buttons work after restarts
        self.end_due.start()
        self.refresh_dirty.start()

    async def cog_unload(self):
        self.end_due.cancel()
        self.refresh_dirty.cancel()

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ── background loops ───────────────────────────────────────
    @tasks.loop(seconds=5)
    async def end_due(self):
        try:
            for g in await self.bot.db.get_due(time.time()):
                t = asyncio.create_task(self._safe_end(g))
                self._tasks.add(t)
                t.add_done_callback(self._tasks.discard)
        except Exception:
            log.exception("end_due loop failed")

    async def _safe_end(self, g):
        try:
            await self.bot.gm.end_giveaway(g)
        except Exception:
            log.exception("Failed to end giveaway %s", g.id)

    @tasks.loop(seconds=15)
    async def refresh_dirty(self):
        gm = self.bot.gm
        ids, gm.dirty = list(gm.dirty), set()
        for gid in ids:
            try:
                g = await self.bot.db.get_giveaway(gid)
                if g and g.status == "active":
                    await gm.refresh(g)
            except Exception:
                log.exception("refresh failed for %s", gid)

    @end_due.before_loop
    @refresh_dirty.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        g = await self.bot.db.get_giveaway_by_message(payload.message_id)
        if g and g.status == "active":
            await self.bot.db.update_giveaway(g.id, status="cancelled")

    # ── resolver ───────────────────────────────────────────────
    async def resolve(self, ctx, ref: Optional[str], status: Optional[str]):
        db = self.bot.db
        if ref:
            n = parse_ref(ref)
            if n is None:
                await ctx.send(embed=err("Give me a giveaway ID, message ID or message link."), ephemeral=True)
                return None
            g = await (db.get_giveaway(n) if n < 10 ** 10 else db.get_giveaway_by_message(n))
            if g is None or g.guild_id != ctx.guild.id:
                await ctx.send(embed=err("Giveaway not found."), ephemeral=True)
                return None
        else:
            g = (await db.latest_giveaway(ctx.guild.id, ctx.channel.id, status)
                 or await db.latest_giveaway(ctx.guild.id, None, status))
            if g is None:
                await ctx.send(embed=err(f"No {status or ''} giveaways found. Pass a giveaway ID."), ephemeral=True)
                return None
        if status and g.status != status:
            await ctx.send(embed=err(f"That giveaway is **{g.status}**, it needs to be **{status}**."), ephemeral=True)
            return None
        return g

    # ── gstart ─────────────────────────────────────────────────
    @commands.hybrid_command(name="gstart", aliases=["gcreate"], description="Start a giveaway")
    @giveaway_manager()
    @app_commands.describe(duration="How long it runs: 30m, 2h, 1d12h, 1w…", winners="Number of winners",
                           file="Image or GIF to show in the giveaway")
    async def gstart(self, ctx: commands.Context, duration: str,
                     winners: commands.Range[int, 1, config.MAX_WINNERS],
                     file: Optional[discord.Attachment] = None, *, flags: GiveawayFlags):
        """Usage: gstart 1d 2 --prize Nitro --role @Member --bonus @Booster=3 (attach an image/GIF to the message)"""
        await ctx.defer(ephemeral=True)
        db, gm = self.bot.db, self.bot.gm

        try:
            secs = parse_duration(duration)
        except ValueError:
            return await ctx.send(embed=err("Invalid duration. Examples: `30m`, `2h`, `1d12h`."), ephemeral=True)
        if not config.MIN_DURATION <= secs <= config.MAX_DURATION:
            return await ctx.send(embed=err("Duration must be between 10 seconds and 1 year."), ephemeral=True)

        prize = flags.prize.strip()
        if not prize or len(prize) > 200:
            return await ctx.send(embed=err("Prize must be 1–200 characters."), ephemeral=True)
        if flags.age < 0 or flags.joined < 0:
            return await ctx.send(embed=err("Age requirements can't be negative."), ephemeral=True)

        # Image / GIF: an uploaded attachment wins over the --image URL
        image, upload = flags.image, None
        if file is None and ctx.message is not None and ctx.message.attachments:
            file = ctx.message.attachments[0]
        if file is not None:
            if not (file.content_type or "").startswith("image/"):
                return await ctx.send(embed=err("The attachment must be an image or GIF."), ephemeral=True)
            if file.size > ctx.guild.filesize_limit:
                return await ctx.send(embed=err("That file is too large for this server's upload limit."), ephemeral=True)
            ext = os.path.splitext(file.filename)[1].lower() or ".png"
            safe_name = f"giveaway{ext}"
            try:
                upload = await file.to_file(filename=safe_name)
            except discord.HTTPException:
                return await ctx.send(embed=err("Couldn't download that attachment."), ephemeral=True)
            image = f"attachment://{safe_name}"
        elif image and not image.startswith(("http://", "https://")):
            return await ctx.send(embed=err("Image must be a direct http(s) URL."), ephemeral=True)

        bonus = {}
        if flags.bonus:
            try:
                bonus = parse_bonus(ctx.guild, flags.bonus)
            except ValueError as e:
                return await ctx.send(embed=err(str(e)), ephemeral=True)

        channel = flags.channel or ctx.channel
        perms = channel.permissions_for(ctx.guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            return await ctx.send(embed=err(f"I need View, Send Messages and Embed Links in {channel.mention}."), ephemeral=True)

        reqs: dict = {}
        if flags.role:
            reqs["role_id"] = flags.role.id
        if bonus:
            reqs["bonus"] = bonus
        if flags.age:
            reqs["age"] = flags.age
        if flags.joined:
            reqs["joined"] = flags.joined

        gid = await db.create_giveaway(
            guild_id=ctx.guild.id, channel_id=channel.id, host_id=ctx.author.id, prize=prize,
            note=flags.note, image=image, winner_count=winners,
            end_time=time.time() + secs, requirements=reqs,
        )
        g = await db.get_giveaway(gid)
        embed = gm.build_embed(g, 0, await gm.color(ctx.guild.id))

        settings = await db.get_settings(ctx.guild.id)
        content, mentions = None, discord.AllowedMentions.none()
        if settings["ping_on_start"] and settings["ping_role_id"]:
            role = ctx.guild.get_role(settings["ping_role_id"])
            if role:
                content, mentions = role.mention, discord.AllowedMentions(roles=[role])

        try:
            send_kwargs = dict(content=content, embed=embed, view=EnterView(self.bot), allowed_mentions=mentions)
            if upload is not None:
                send_kwargs["file"] = upload
            msg = await channel.send(**send_kwargs)
        except discord.HTTPException as e:
            await db.delete_giveaway(gid)
            return await ctx.send(embed=err(f"Couldn't post the giveaway: {e.text}"), ephemeral=True)
        await db.update_giveaway(gid, message_id=msg.id)

        if ctx.interaction is None:
            try:
                await ctx.message.delete()
            except discord.HTTPException:
                pass
        await ctx.send(
            embed=ok(f"Giveaway **#{gid}** started in {channel.mention} — ends in {format_duration(secs)}. [Jump]({msg.jump_url})"),
            ephemeral=True, delete_after=15,
        )

    # ── gend ───────────────────────────────────────────────────
    @commands.hybrid_command(name="gend", aliases=["gstop"], description="End a giveaway right now")
    @giveaway_manager()
    @app_commands.describe(giveaway="Giveaway ID, message ID or link (default: latest active here)")
    async def gend(self, ctx: commands.Context, giveaway: Optional[str] = None):
        await ctx.defer(ephemeral=True)
        g = await self.resolve(ctx, giveaway, "active")
        if g is None:
            return
        winners = await self.bot.gm.end_giveaway(g)
        if winners is None:
            return await ctx.send(embed=warn("That giveaway is already ending."), ephemeral=True)
        await ctx.send(embed=ok(f"Ended **{g.prize}** with **{len(winners)}** winner(s)."), ephemeral=True)

    # ── greroll ────────────────────────────────────────────────
    @commands.hybrid_command(name="greroll", description="Pick new winner(s) for an ended giveaway")
    @giveaway_manager()
    @app_commands.describe(giveaway="Giveaway ID, message ID or link (default: latest ended here)",
                           amount="How many new winners")
    async def greroll(self, ctx: commands.Context, giveaway: Optional[str] = None,
                      amount: commands.Range[int, 1, config.MAX_WINNERS] = 1):
        await ctx.defer(ephemeral=True)
        g = await self.resolve(ctx, giveaway, "ended")
        if g is None:
            return
        new = await self.bot.gm.reroll(g, amount)
        if not new:
            return await ctx.send(embed=warn("No eligible participants left to reroll."), ephemeral=True)
        await ctx.send(embed=ok(f"Rerolled **{g.prize}**: {', '.join(f'<@{u}>' for u in new)}"), ephemeral=True)

    # ── gmanage ────────────────────────────────────────────────
    @commands.hybrid_command(name="gmanage", description="Open the management panel for a giveaway")
    @giveaway_manager()
    @app_commands.describe(giveaway="Giveaway ID, message ID or link (leave empty to pick from a list)")
    async def gmanage(self, ctx: commands.Context, giveaway: Optional[str] = None):
        await ctx.defer(ephemeral=True)
        if giveaway:
            g = await self.resolve(ctx, giveaway, None)
            if g is None:
                return
            view = ManageView(self.bot, g, ctx.author.id)
            view.message = await ctx.send(embed=await self.bot.gm.panel_embed(g), view=view, ephemeral=True)
            return
        gws = await self.bot.db.list_giveaways(ctx.guild.id, limit=25)
        if not gws:
            return await ctx.send(embed=err("This server has no giveaways yet."), ephemeral=True)
        await ctx.send(embed=info("Pick a giveaway to manage:"), view=GiveawayPicker(self.bot, ctx.author.id, gws), ephemeral=True)

    # ── glist ──────────────────────────────────────────────────
    @commands.hybrid_command(name="glist", description="List active giveaways in this server")
    async def glist(self, ctx: commands.Context):
        gws = await self.bot.db.list_giveaways(ctx.guild.id, limit=100, active_only=True)
        if not gws:
            return await ctx.send(embed=info("No active giveaways right now."), ephemeral=True)
        lines = [f"`#{g.id}` **{g.prize}** — ends {ts(g.end_time)} • <#{g.channel_id}> • [jump]({g.jump_url})" for g in gws]
        pages = paginate(lines, per_page=8, title=f"{E.GIVEAWAY} Active giveaways")
        await send_pages(ctx, ctx.author.id, pages)


async def setup(bot):
    await bot.add_cog(Giveaways(bot))
