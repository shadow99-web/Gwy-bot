import discord
from discord import app_commands
from discord.ext import commands

import emoji as E
from utils import err, giveaway_manager, info, ok, paginate, ts, warn
from views import ConfigView, ConfirmView, send_pages


class Settings(commands.Cog):
    """Manager/ping roles, bans, and server config."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ── owner sync ─────────────────────────────────────────────
    @commands.command(name="gsync", hidden=True)
    @commands.is_owner()
    async def gsync(self, ctx):
        synced = await self.bot.tree.sync()
        await ctx.send(embed=ok(f"Synced **{len(synced)}** slash command(s)."))

    # ── giveaway (help + config) ───────────────────────────────
    @commands.hybrid_group(name="giveaway", description="Giveaway help and configuration", invoke_without_command=True)
    async def giveaway(self, ctx: commands.Context):
        p = ctx.clean_prefix
        text = (
            f"**Hosting**\n"
            f"`{p}gstart <duration> <winners> --prize <text> [--role] [--bonus] [--age] [--joined] [--channel] [--note] [--image]`\n"
            f"`{p}gend [id]` • `{p}greroll [id] [amount]` • `{p}gmanage [id]` • `{p}glist`\n\n"
            f"**Setup** (Manage Server)\n"
            f"`{p}giveaway config` • `{p}gmanager role set/reset` • `{p}gping role set/reset`\n\n"
            f"**Bans**\n"
            f"`{p}gban user add/remove/show` • `{p}reset gban`\n\n"
            f"**Example**\n`{p}gstart 1d12h 2 --prize Discord Nitro --role @Member --bonus @Booster=3, @VIP=2 --age 30`"
        )
        await ctx.send(embed=info(text, title=f"{E.GIVEAWAY} Giveaway bot"))

    @giveaway.command(name="config", description="View and change giveaway settings")
    @commands.has_permissions(manage_guild=True)
    async def giveaway_config(self, ctx: commands.Context):
        settings = await self.bot.db.get_settings(ctx.guild.id)
        embed = await self.bot.gm.config_embed(ctx.guild, settings)
        await ctx.send(embed=embed, view=ConfigView(self.bot, ctx.author.id, ctx.guild, settings), ephemeral=True)

    # ── gmanager role ──────────────────────────────────────────
    @commands.hybrid_group(name="gmanager", description="Choose who can manage giveaways", invoke_without_command=True)
    async def gmanager(self, ctx: commands.Context):
        s = await self.bot.db.get_settings(ctx.guild.id)
        role = ctx.guild.get_role(s["manager_role_id"]) if s["manager_role_id"] else None
        await ctx.send(embed=info(
            f"{E.ROLE} Manager role: {role.mention if role else '`not set`'}\n"
            f"Use `{ctx.clean_prefix}gmanager role set <role>` or `... reset`.",
        ), ephemeral=True)

    @gmanager.group(name="role", description="Manager role settings", invoke_without_command=True)
    async def gmanager_role(self, ctx: commands.Context):
        await self.gmanager(ctx)

    @gmanager_role.command(name="set", description="Set the giveaway manager role")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(role="Members with this role can run giveaway commands")
    async def gmanager_role_set(self, ctx: commands.Context, role: discord.Role):
        if role.is_default():
            return await ctx.send(embed=err("You can't use @everyone as the manager role."), ephemeral=True)
        await self.bot.db.set_setting(ctx.guild.id, "manager_role_id", role.id)
        await ctx.send(embed=ok(f"Giveaway manager role set to {role.mention}."),
                       allowed_mentions=discord.AllowedMentions.none())

    @gmanager_role.command(name="reset", description="Remove the giveaway manager role")
    @commands.has_permissions(manage_guild=True)
    async def gmanager_role_reset(self, ctx: commands.Context):
        await self.bot.db.set_setting(ctx.guild.id, "manager_role_id", None)
        await ctx.send(embed=ok("Manager role cleared. Only members with **Manage Server** can manage giveaways."))

    # ── gping role ─────────────────────────────────────────────
    @commands.hybrid_group(name="gping", description="Choose which role is pinged for new giveaways", invoke_without_command=True)
    async def gping(self, ctx: commands.Context):
        s = await self.bot.db.get_settings(ctx.guild.id)
        role = ctx.guild.get_role(s["ping_role_id"]) if s["ping_role_id"] else None
        await ctx.send(embed=info(
            f"{E.PING} Ping role: {role.mention if role else '`not set`'}\n"
            f"Use `{ctx.clean_prefix}gping role set <role>` or `... reset`.",
        ), ephemeral=True)

    @gping.group(name="role", description="Ping role settings", invoke_without_command=True)
    async def gping_role(self, ctx: commands.Context):
        await self.gping(ctx)

    @gping_role.command(name="set", description="Set the role pinged when a giveaway starts")
    @commands.has_permissions(manage_guild=True)
    @app_commands.describe(role="Role to ping on every new giveaway")
    async def gping_role_set(self, ctx: commands.Context, role: discord.Role):
        await self.bot.db.set_setting(ctx.guild.id, "ping_role_id", role.id)
        await ctx.send(embed=ok(f"New giveaways will ping {role.mention}."),
                       allowed_mentions=discord.AllowedMentions.none())

    @gping_role.command(name="reset", description="Stop pinging a role for new giveaways")
    @commands.has_permissions(manage_guild=True)
    async def gping_role_reset(self, ctx: commands.Context):
        await self.bot.db.set_setting(ctx.guild.id, "ping_role_id", None)
        await ctx.send(embed=ok("Ping role cleared."))

    # ── gban user ──────────────────────────────────────────────
    @commands.hybrid_group(name="gban", description="Ban users from giveaways", invoke_without_command=True)
    @giveaway_manager()
    async def gban(self, ctx: commands.Context):
        await ctx.send(embed=info(f"Use `{ctx.clean_prefix}gban user add/remove/show`."), ephemeral=True)

    @gban.group(name="user", description="Manage banned users", invoke_without_command=True)
    @giveaway_manager()
    async def gban_user(self, ctx: commands.Context):
        await self.gban(ctx)

    @gban_user.command(name="add", description="Ban a user from entering giveaways")
    @giveaway_manager()
    @app_commands.describe(user="User to ban", reason="Why they're banned")
    async def gban_user_add(self, ctx: commands.Context, user: discord.User, *, reason: str = None):
        if user.bot:
            return await ctx.send(embed=err("Bots can't enter giveaways anyway."), ephemeral=True)
        db = self.bot.db
        if await db.is_banned(ctx.guild.id, user.id):
            return await ctx.send(embed=warn(f"{user.mention} is already banned."), ephemeral=True)
        await db.add_ban(ctx.guild.id, user.id, (reason or "")[:200] or None, ctx.author.id)
        removed = await db.remove_user_active_entries(ctx.guild.id, user.id)
        self.bot.gm.dirty.update(removed)
        extra = f" Removed from **{len(removed)}** active giveaway(s)." if removed else ""
        await ctx.send(embed=ok(f"{E.BAN} {user.mention} is now banned from giveaways.{extra}"),
                       allowed_mentions=discord.AllowedMentions.none())

    @gban_user.command(name="remove", description="Let a user enter giveaways again")
    @giveaway_manager()
    @app_commands.describe(user="User to unban")
    async def gban_user_remove(self, ctx: commands.Context, user: discord.User):
        if await self.bot.db.remove_ban(ctx.guild.id, user.id):
            await ctx.send(embed=ok(f"{user.mention} can enter giveaways again."),
                           allowed_mentions=discord.AllowedMentions.none())
        else:
            await ctx.send(embed=err(f"{user.mention} isn't banned."), ephemeral=True,
                           allowed_mentions=discord.AllowedMentions.none())

    @gban_user.command(name="show", description="Show everyone banned from giveaways")
    @giveaway_manager()
    async def gban_user_show(self, ctx: commands.Context):
        bans = await self.bot.db.get_bans(ctx.guild.id)
        if not bans:
            return await ctx.send(embed=info("Nobody is banned from giveaways."), ephemeral=True)
        lines = []
        for i, b in enumerate(bans, 1):
            reason = f" — {b['reason']}" if b["reason"] else ""
            lines.append(f"`{i}.` <@{b['user_id']}> (`{b['user_id']}`){reason}\n└ by <@{b['banned_by']}> {ts(b['banned_at'])}")
        pages = paginate(lines, per_page=8, title=f"{E.BAN} Giveaway bans ({len(bans)})")
        await send_pages(ctx, ctx.author.id, pages, allowed_mentions=discord.AllowedMentions.none())

    # ── reset gban ─────────────────────────────────────────────
    @commands.hybrid_group(name="reset", description="Reset giveaway data", invoke_without_command=True)
    async def reset(self, ctx: commands.Context):
        await ctx.send(embed=info(f"Available: `{ctx.clean_prefix}reset gban`"), ephemeral=True)

    @reset.command(name="gban", description="Unban everyone from giveaways")
    @commands.has_permissions(manage_guild=True)
    async def reset_gban(self, ctx: commands.Context):
        count = await self.bot.db.count_bans(ctx.guild.id)
        if not count:
            return await ctx.send(embed=info("There are no giveaway bans to reset."), ephemeral=True)
        view = ConfirmView(ctx.author.id)
        view.message = await ctx.send(
            embed=warn(f"Remove all **{count}** giveaway ban(s)? This can't be undone."), view=view, ephemeral=True)
        await view.wait()
        if view.value:
            cleared = await self.bot.db.clear_bans(ctx.guild.id)
            await ctx.send(embed=ok(f"Cleared **{cleared}** giveaway ban(s)."), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Settings(bot))
