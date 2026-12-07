from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

import config
import emoji as E
from views import OwnerOnlyView

LINE = "━━━━━━━━━━━━━━━━━━━━"
MANAGER = "Manage Server or the giveaway manager role"
ADMIN = "Manage Server"


def _e(value: str) -> Optional[str]:
    return str(value) or None


def fmt(text: str, p: str) -> str:
    return text.replace("{p}", p)


# ───────────────────────── category list (dropdown 1) ─────────────────────────
CATEGORIES = [
    ("home", "Home", "Overview of Zippy", E.GIVEAWAY),
    ("hosting", "Hosting", "Start, end, reroll & manage", E.PRIZE),
    ("options", "Giveaway options", "Requirements, bonus entries, images", E.REQUIREMENTS),
    ("setup", "Setup", "Roles, pings & settings", E.SETTINGS),
    ("bans", "Bans", "Block users from giveaways", E.BAN),
    ("howto", "How it works", "Entering, winners, permissions", E.INFO),
]

# Group commands that have no page of their own jump to a category page
GROUP_TO_CATEGORY = {"gmanager": "setup", "gping": "setup", "gban": "bans", "reset": "bans", "giveaway": "home"}

# ───────────────────────── per-command data (dropdown 2) ─────────────────────────
COMMANDS: dict[str, dict] = {
    "gstart": dict(
        emoji=E.GIVEAWAY, cat="hosting",
        usage="{p}gstart <duration> <winners> --prize <text> [options]",
        summary="Start a new giveaway",
        long=(
            "Posts a giveaway embed with an **Enter** button. Members press it to join and the bot keeps the "
            "entry count updated live. When the time runs out Zippy picks the winners, edits the embed, "
            "announces them in the channel and DMs them.\n\n"
            "`<duration>` is how long it runs (`30m`, `2h`, `1d12h`) and `<winners>` is how many people win (1–50). "
            "Extras like role requirements, bonus entries or an image are added with options (see **Giveaway options**)."
        ),
        examples=[
            ("{p}gstart 30m 1 --prize Discord Nitro", "Simple 30-minute giveaway with one winner."),
            ("{p}gstart 1d 3 --prize $50 Gift Card --role @Member --age 30", "Members only, accounts must be 30+ days old."),
            ("{p}gstart 2d 1 --prize Steam Key --bonus @Booster=3, @VIP=2 --channel #giveaways", "Boosters get +3 entries, VIPs +2, posted in #giveaways."),
        ],
        perm=MANAGER, aliases=["gcreate"],
        notes=[
            "Duration: 10 seconds to 1 year.",
            "Attach an image or GIF to your message to show it in the giveaway.",
            "Put a **space** before every `--option`.",
            "If a ping role is set, it's pinged when the giveaway starts.",
        ],
    ),
    "gend": dict(
        emoji=E.END, cat="hosting",
        usage="{p}gend [id]",
        summary="End a giveaway right now",
        long=(
            "Ends an active giveaway immediately: winners are drawn, the embed is updated and the winners are "
            "announced and DMed, exactly like when the timer runs out.\n\n"
            "`[id]` can be the giveaway number (`#12`), a message ID or a message link. "
            "Leave it empty to end the latest active giveaway in the current channel."
        ),
        examples=[
            ("{p}gend", "Ends the latest active giveaway in this channel."),
            ("{p}gend 12", "Ends giveaway #12 (the ID is in the embed footer)."),
            ("{p}gend https://discord.com/channels/111/222/333", "Ends the giveaway from a message link."),
        ],
        perm=MANAGER, aliases=["gstop"],
        notes=["Only works on active giveaways.", "Need more winners later? Use `greroll`."],
    ),
    "greroll": dict(
        emoji=E.REROLL, cat="hosting",
        usage="{p}greroll [id] [amount]",
        summary="Pick new winners for an ended giveaway",
        long=(
            "Draws new winner(s) from the entries of an **ended** giveaway. People who already won are skipped, "
            "and anyone who left the server, got banned or lost the required role is ignored.\n\n"
            "`[amount]` is how many new winners to pick (default 1)."
        ),
        examples=[
            ("{p}greroll", "Rerolls 1 winner on the latest ended giveaway in this channel."),
            ("{p}greroll 12 2", "Picks 2 new winners for giveaway #12."),
        ],
        perm=MANAGER, aliases=[],
        notes=["The new winners are announced and DMed.", "If nobody eligible is left you'll be told."],
    ),
    "gmanage": dict(
        emoji=E.SETTINGS, cat="hosting",
        usage="{p}gmanage [id]",
        summary="Interactive panel for a giveaway",
        long=(
            "Opens a control panel with buttons:\n"
            f"{E.END}**End now** • {E.REROLL}**Reroll** • {E.EDIT}**Edit** (prize & winners) • "
            f"{E.EXTEND}**Time** (add or remove time) • {E.LIST}**Entries** • {E.DELETE}**Cancel giveaway**.\n\n"
            "Without an ID you get a dropdown of the server's latest giveaways to choose from."
        ),
        examples=[
            ("{p}gmanage", "Pick a giveaway from a list."),
            ("{p}gmanage 12", "Open the panel for giveaway #12."),
        ],
        perm=MANAGER, aliases=[],
        notes=[
            "In the **Time** button use `2h` to add time or `-30m` to remove it.",
            "Only the person who opened the panel can use its buttons.",
        ],
    ),
    "glist": dict(
        emoji=E.LIST, cat="hosting",
        usage="{p}glist",
        summary="List active giveaways",
        long="Shows every giveaway that's currently running in the server with its ID, prize, end time and a jump link.",
        examples=[("{p}glist", "See all running giveaways.")],
        perm="Everyone", aliases=[],
        notes=["Long lists are split into pages with Prev/Next buttons."],
    ),
    "giveaway config": dict(
        emoji=E.SETTINGS, cat="setup",
        usage="{p}giveaway config",
        summary="Server settings panel",
        long=(
            "Shows the current settings with buttons to change them:\n"
            "• **DM winners** – send winners a private message\n"
            "• **Ping on start** – ping the ping role when a giveaway starts\n"
            "• **Set / Reset colour** – the colour of giveaway embeds"
        ),
        examples=[("{p}giveaway config", "Open the settings panel.")],
        perm=ADMIN, aliases=[],
        notes=["`" + "{p}giveaway" + "` on its own shows a quick command overview."],
    ),
    "gmanager role set": dict(
        emoji=E.ROLE, cat="setup",
        usage="{p}gmanager role set <role>",
        summary="Choose the giveaway manager role",
        long=(
            "Members with this role can run `gstart`, `gend`, `greroll`, `gmanage` and the `gban user` commands "
            "without needing **Manage Server**. Settings commands (config, roles, `reset gban`) still need Manage Server."
        ),
        examples=[("{p}gmanager role set @Giveaway Staff", "Let your staff role host giveaways.")],
        perm=ADMIN, aliases=[],
        notes=["`@everyone` can't be used.", "Only one manager role per server."],
    ),
    "gmanager role reset": dict(
        emoji=E.ROLE, cat="setup",
        usage="{p}gmanager role reset",
        summary="Remove the giveaway manager role",
        long="Clears the manager role. Only members with **Manage Server** can manage giveaways again.",
        examples=[("{p}gmanager role reset", "Remove the manager role.")],
        perm=ADMIN, aliases=[], notes=[],
    ),
    "gping role set": dict(
        emoji=E.PING, cat="setup",
        usage="{p}gping role set <role>",
        summary="Role pinged when a giveaway starts",
        long=(
            "Every new giveaway pings this role above the embed so your community gets notified. "
            "Turn pinging on or off any time with **Ping on start** in `giveaway config`."
        ),
        examples=[("{p}gping role set @Giveaway Pings", "Ping your giveaway notification role.")],
        perm=ADMIN, aliases=[],
        notes=["Make sure Zippy can mention the role (or the role is mentionable)."],
    ),
    "gping role reset": dict(
        emoji=E.PING, cat="setup",
        usage="{p}gping role reset",
        summary="Stop pinging a role",
        long="Removes the ping role so new giveaways don't ping anyone.",
        examples=[("{p}gping role reset", "Stop pinging on new giveaways.")],
        perm=ADMIN, aliases=[], notes=[],
    ),
    "gban user add": dict(
        emoji=E.BAN, cat="bans",
        usage="{p}gban user add <user> [reason]",
        summary="Ban someone from giveaways",
        long=(
            "Blocks a user from entering giveaways in this server and removes them from every active giveaway. "
            "You can mention them or paste their user ID, even if they left the server."
        ),
        examples=[
            ("{p}gban user add @User alt account abuse", "Ban with a reason."),
            ("{p}gban user add 123456789012345678", "Ban by user ID."),
        ],
        perm=MANAGER, aliases=[],
        notes=["Bots can't be banned.", "Banned users also can't win rerolls."],
    ),
    "gban user remove": dict(
        emoji=E.SUCCESS, cat="bans",
        usage="{p}gban user remove <user>",
        summary="Unban someone from giveaways",
        long="Lets a banned user enter giveaways again.",
        examples=[("{p}gban user remove @User", "Unban a user.")],
        perm=MANAGER, aliases=[], notes=[],
    ),
    "gban user show": dict(
        emoji=E.LIST, cat="bans",
        usage="{p}gban user show",
        summary="List everyone banned from giveaways",
        long="Shows every banned user with the reason, who banned them and when, split into pages.",
        examples=[("{p}gban user show", "View the ban list.")],
        perm=MANAGER, aliases=[], notes=[],
    ),
    "reset gban": dict(
        emoji=E.DELETE, cat="bans",
        usage="{p}reset gban",
        summary="Unban everyone at once",
        long="Removes **all** giveaway bans in the server. You'll be asked to confirm because it can't be undone.",
        examples=[("{p}reset gban", "Clear the whole ban list (asks to confirm).")],
        perm=ADMIN, aliases=[], notes=[],
    ),
    "help": dict(
        emoji=E.INFO, cat="home",
        usage="{p}help [command]",
        summary="This menu",
        long="Shows the help menu. Add a command name to jump straight to its detailed page.",
        examples=[
            ("{p}help", "Open the help menu."),
            ("{p}help gstart", "Detailed help for gstart."),
            ("{p}help gban user add", "Works with subcommands too."),
        ],
        perm="Everyone", aliases=["h", "commands"], notes=[],
    ),
}


# ───────────────────────── page builders ─────────────────────────
def _base(color: discord.Color, bot: commands.Bot) -> discord.Embed:
    emb = discord.Embed(color=color)
    if bot.user:
        emb.set_thumbnail(url=bot.user.display_avatar.url)
    return emb


def _category_commands(cat: str) -> list[tuple[str, dict]]:
    return [(k, d) for k, d in COMMANDS.items() if d["cat"] == cat and k != "help"]


def build_category(cat: str, p: str, bot: commands.Bot, color: discord.Color) -> discord.Embed:
    emb = _base(color, bot)
    titles = {
        "hosting": (f"{E.PRIZE}Hosting giveaways", "Everything you need to run a giveaway. Each command shows an example."),
        "setup": (f"{E.SETTINGS}Setup", "Configure who can host and what happens when giveaways start."),
        "bans": (f"{E.BAN}Giveaway bans", "Keep rule-breakers out of your giveaways."),
    }
    title, intro = titles[cat]
    parts = [f"{intro}\n{LINE}"]
    for key, d in _category_commands(cat):
        example = fmt(d["examples"][0][0], p)
        parts.append(
            f"{d['emoji']}**`{fmt(d['usage'], p)}`**\n"
            f"└ {d['summary']}\n"
            f"└ Example: `{example}`"
        )
    emb.title = title
    emb.description = "\n\n".join(parts)
    emb.set_footer(text="Pick a command in the second dropdown for a detailed explanation")
    return emb


def build_options(p: str, bot: commands.Bot, color: discord.Color) -> discord.Embed:
    emb = _base(color, bot)
    emb.title = f"{E.REQUIREMENTS}Giveaway options"
    emb.description = (
        f"Add these after `{p}gstart <duration> <winners>`. "
        f"**Put a space before each `--`.**\n{LINE}\n"
        f"`--prize <text>` — **required.** What you're giving away.\n└ `--prize Discord Nitro`\n\n"
        f"`--role @Role` — Only members with this role can enter.\n└ `--role @Member`\n\n"
        f"{E.BONUS}`--bonus @Role=3, @Role2=2` — Extra entries for roles. More entries = better odds. "
        f"No quotes needed.\n└ `--bonus @Booster=3, @VIP=2`\n\n"
        f"`--age <days>` — Minimum Discord account age.\n└ `--age 30`\n\n"
        f"`--joined <days>` — Minimum time in your server.\n└ `--joined 7`\n\n"
        f"`--channel #channel` — Post it in another channel.\n└ `--channel #giveaways`\n\n"
        f"`--note <text>` — Extra text above the details.\n└ `--note Must be active in chat!`\n\n"
        f"`--image <url>` — Image link. Or simply **attach an image/GIF** to your message."
    )
    emb.add_field(
        name="Full example",
        value=f"```{p}gstart 1d12h 2 --prize Nitro --role @Member --bonus @Booster=3 --age 30 --note Good luck!```",
        inline=False,
    )
    emb.set_footer(text="On slash commands these show up as separate options")
    return emb


def build_howto(p: str, bot: commands.Bot, color: discord.Color) -> discord.Embed:
    emb = _base(color, bot)
    emb.title = f"{E.INFO}How it works"
    emb.description = (
        f"{E.TIME}**Durations**\n`30s` `10m` `2h` `1d` `1w` — or combine: `1d12h30m`\n\n"
        f"{E.LIST}**Giveaway IDs**\nAnywhere `[id]` appears you can use the giveaway number (shown in the embed footer, "
        f"like `#12`), a message ID or a message link. Leave it empty to use the latest giveaway in the channel.\n\n"
        f"{E.ENTER}**Entering**\nPress **Enter** to join, press it again to leave. **Participants** shows the total "
        f"entries and your own.\n\n"
        f"{E.WINNER}**Picking winners**\nWinners are checked when the giveaway ends: people who left, got banned "
        f"or lost the required role are skipped.\n\n"
        f"{E.BONUS}**Bonus entries**\nEvery bonus role adds extra entries, so someone with two bonus roles gets both."
    )
    emb.add_field(
        name=f"{E.ROLE}Who can use what",
        value=(
            f"**Everyone:** `{p}glist`, `{p}help`\n"
            f"**{MANAGER}:** `gstart` `gend` `greroll` `gmanage` `gban user …`\n"
            f"**{ADMIN}:** `giveaway config` `gmanager` `gping` `reset gban`"
        ),
        inline=False,
    )
    emb.set_footer(text="Zippy • good luck!")
    return emb


def build_home(p: str, bot: commands.Bot, color: discord.Color) -> discord.Embed:
    emb = _base(color, bot)
    emb.title = f"{E.ZIPPY}Zippy — Giveaways at lightning speed"
    emb.description = (
        f"{E.GIVEAWAY}Start, manage and reroll giveaways in seconds, with role requirements, "
        f"bonus entries, images & GIFs.\n{LINE}\n"
        f"**{E.INFO}How to use this menu**\n"
        f"• First dropdown: browse a **category** (every command + an example)\n"
        f"• Second dropdown: open **one command** with a full explanation"
    )
    emb.add_field(name=f"{E.PRIZE}Hosting", value=f"`{p}gstart` `{p}gend` `{p}greroll`\n`{p}gmanage` `{p}glist`")
    emb.add_field(name=f"{E.SETTINGS}Setup", value=f"`{p}giveaway config`\n`{p}gmanager` `{p}gping`")
    emb.add_field(name=f"{E.BAN}Bans", value=f"`{p}gban user add`\n`{p}gban user show`\n`{p}reset gban`")
    emb.add_field(name=f"{E.SPARKLE}Quick start", value=f"```{p}gstart 1h 1 --prize Discord Nitro```", inline=False)
    emb.add_field(name=f"{E.SERVERS}Servers", value=str(len(bot.guilds)))
    emb.add_field(name=f"{E.LATENCY}Ping", value=f"{round(bot.latency * 1000)} ms")
    emb.add_field(name=f"{E.KEY}Prefix", value=f"`{p}` or `/`")
    emb.set_footer(text="Use help <command> for a detailed page, e.g. help gstart")
    return emb


def build_page(key: str, p: str, bot: commands.Bot, color: discord.Color) -> discord.Embed:
    if key == "home":
        return build_home(p, bot, color)
    if key == "options":
        return build_options(p, bot, color)
    if key == "howto":
        return build_howto(p, bot, color)
    return build_category(key, p, bot, color)


def build_detail(key: str, p: str, bot: commands.Bot, color: discord.Color) -> discord.Embed:
    d = COMMANDS[key]
    emb = _base(color, bot)
    emb.title = f"{d['emoji']}{p}{key}"
    emb.description = f"{fmt(d['long'], p)}\n{LINE}"
    emb.add_field(name=f"{E.BOOK}Usage", value=f"```{fmt(d['usage'], p)}```", inline=False)
    examples = "\n".join(f"`{fmt(cmd, p)}`\n└ {note}" for cmd, note in d["examples"])
    emb.add_field(name=f"{E.BULB}Examples", value=examples[:1024], inline=False)
    emb.add_field(name=f"{E.ROLE}Who can use it", value=d["perm"], inline=True)
    emb.add_field(name=f"{E.SLASH}Slash version", value=f"`/{key}`", inline=True)
    if d["aliases"]:
        emb.add_field(name=f"{E.ALIAS}Aliases", value=" ".join(f"`{p}{a}`" for a in d["aliases"]), inline=True)
    if d["notes"]:
        emb.add_field(name=f"{E.NOTE}Good to know", value="\n".join(f"• {fmt(n, p)}" for n in d["notes"])[:1024], inline=False)
    emb.set_footer(text=f"Category: {d['cat'].title()}  •  <required>  [optional]")
    return emb


def build_command_help(cmd: commands.Command, p: str, color: discord.Color) -> discord.Embed:
    """Fallback for commands without a custom page."""
    emb = discord.Embed(
        title=f"{E.ZIPPY}{p}{cmd.qualified_name}",
        description=(cmd.description or cmd.help or "No description.").split("\n")[0],
        color=color,
    )
    sig = f" {cmd.signature}" if cmd.signature else ""
    emb.add_field(name="Usage", value=f"```{p}{cmd.qualified_name}{sig}```", inline=False)
    if cmd.aliases:
        emb.add_field(name="Aliases", value=" ".join(f"`{p}{a}`" for a in cmd.aliases))
    return emb


# ───────────────────────── view ─────────────────────────
class HelpView(OwnerOnlyView):
    def __init__(self, bot, owner_id: int, prefix: str, color: discord.Color):
        super().__init__(timeout=240)
        self.bot, self.owner_id, self.prefix, self.color = bot, owner_id, prefix, color
        self.message: Optional[discord.Message] = None

        self.cat_select = discord.ui.Select(
            placeholder="Browse a category…", row=0,
            options=[
                discord.SelectOption(label=label, value=key, description=desc, emoji=_e(emoji))
                for key, label, desc, emoji in CATEGORIES
            ],
        )
        self.cat_select.callback = self.on_category
        self.add_item(self.cat_select)

        self.cmd_select = discord.ui.Select(
            placeholder="Detailed help for a command…", row=1,
            options=[
                discord.SelectOption(label=f"{prefix}{key}"[:100], value=key, description=d["summary"][:100], emoji=_e(d["emoji"]))
                for key, d in COMMANDS.items()
            ],
        )
        self.cmd_select.callback = self.on_command
        self.add_item(self.cmd_select)

    async def on_category(self, interaction: discord.Interaction):
        embed = build_page(self.cat_select.values[0], self.prefix, self.bot, self.color)
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_command(self, interaction: discord.Interaction):
        embed = build_detail(self.cmd_select.values[0], self.prefix, self.bot, self.color)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Home", emoji=_e(E.GIVEAWAY), style=discord.ButtonStyle.primary, row=2)
    async def home(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(embed=build_home(self.prefix, self.bot, self.color), view=self)

    async def on_timeout(self):
        for c in self.children:
            c.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


# ───────────────────────── cog ─────────────────────────
class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="help", aliases=["h", "commands"], description="Show Zippy's commands")
    @app_commands.describe(command="A command to get details about, e.g. gstart")
    async def help(self, ctx: commands.Context, *, command: Optional[str] = None):
        p = ctx.clean_prefix
        color = await self.bot.gm.color(ctx.guild.id) if ctx.guild else discord.Color(config.DEFAULT_COLOR)

        if command:
            name = command.strip()
            if name.startswith(p):
                name = name[len(p):]
            cmd = self.bot.get_command(name.lower())
            if cmd is None or cmd.hidden:
                return await ctx.send(
                    embed=discord.Embed(description=f"{E.ERROR}No command called `{command}`. Try `{p}help`.", color=0xED4245),
                    ephemeral=True,
                )
            key = cmd.qualified_name
            if key in COMMANDS:
                return await ctx.send(embed=build_detail(key, p, self.bot, color))
            if key in GROUP_TO_CATEGORY:
                return await ctx.send(embed=build_page(GROUP_TO_CATEGORY[key], p, self.bot, color))
            return await ctx.send(embed=build_command_help(cmd, p, color))

        view = HelpView(self.bot, ctx.author.id, p, color)
        view.message = await ctx.send(embed=build_home(p, self.bot, color), view=view)

    @help.autocomplete("command")
    async def help_autocomplete(self, interaction: discord.Interaction, current: str):
        names = sorted(c.qualified_name for c in self.bot.walk_commands() if not c.hidden and c.name != "help")
        return [app_commands.Choice(name=n, value=n) for n in names if current.lower() in n.lower()][:25]


async def setup(bot):
    await bot.add_cog(Help(bot))
