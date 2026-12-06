from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

import config
import emoji as E
from views import OwnerOnlyView

LINE = "━━━━━━━━━━━━━━━━━━━━"


def _e(value: str) -> Optional[str]:
    return value or None


# key, label, short description, emoji
CATEGORIES = [
    ("home", "Home", "Overview of Zippy", E.GIVEAWAY),
    ("hosting", "Hosting", "Start, end, reroll & manage", E.PRIZE),
    ("options", "Giveaway options", "Requirements, bonus entries, images", E.REQUIREMENTS),
    ("setup", "Setup", "Roles, pings & settings", E.SETTINGS),
    ("bans", "Bans", "Block users from giveaways", E.BAN),
    ("tips", "Tips & formats", "Durations, IDs, how entering works", E.INFO),
]


def build_page(key: str, p: str, bot: commands.Bot, color: discord.Color) -> discord.Embed:
    emb = discord.Embed(color=color)
    if bot.user:
        emb.set_thumbnail(url=bot.user.display_avatar.url)

    if key == "home":
        emb.title = f" Zippy — Giveaways at lightning speed"
        emb.description = (
            f"{E.GIVEAWAY} Start, manage and reroll giveaways in seconds, "
            f"with role requirements, bonus entries, images & GIFs.\n{LINE}"
        )
        emb.add_field(
            name=f"{E.PRIZE} Hosting",
            value=f"`{p}gstart` `{p}gend` `{p}greroll`\n`{p}gmanage` `{p}glist`",
        )
        emb.add_field(
            name=f"{E.SETTINGS} Setup",
            value=f"`{p}giveaway config`\n`{p}gmanager` `{p}gping`",
        )
        emb.add_field(name=f"{E.BAN} Bans", value=f"`{p}gban user add`\n`{p}gban user show`\n`{p}reset gban`")
        emb.add_field(
            name=" > Quick start",
            value=f"```{p}gstart 1h 1 --prize Discord Nitro```",
            inline=False,
        )
        emb.add_field(name=" **Servers** ", value=str(len(bot.guilds)))
        emb.add_field(name=" **Ping** ", value=f"{round(bot.latency * 1000)} ms")
        emb.add_field(name=" **Prefix** ", value=f"`{p}` or `/`")
        emb.set_footer(text="Pick a category below  •  Use help <command> for details")

    elif key == "hosting":
        emb.title = f"{E.PRIZE} Hosting giveaways"
        emb.description = (
            f"{LINE}\n"
            f"{E.GIVEAWAY} **`{p}gstart <duration> <winners> --prize <text>`**\n"
            f"└ Start a giveaway. See *Giveaway options* for extras.\n\n"
            f"{E.END} **`{p}gend [id]`**\n"
            f"└ End a giveaway right now and pick winners.\n\n"
            f"{E.REROLL} **`{p}greroll [id] [amount]`**\n"
            f"└ Pick new winner(s) from an ended giveaway.\n\n"
            f"{E.SETTINGS} **`{p}gmanage [id]`**\n"
            f"└ Interactive panel: end, reroll, edit, change time, entries, cancel.\n\n"
            f"{E.LIST} **`{p}glist`**\n"
            f"└ See every active giveaway in the server."
        )
        emb.set_footer(text="Needs Manage Server or the giveaway manager role")

    elif key == "options":
        emb.title = f"{E.REQUIREMENTS} Giveaway options"
        emb.description = (
            f"Add these after `{p}gstart <duration> <winners>`\n{LINE}\n"
            f"`--prize <text>` — **required**, what you're giving away\n"
            f"`--role @Role` — role needed to enter\n"
            f"`--bonus \"@Role=3, VIP=2\"` — {E.BONUS} extra entries per role\n"
            f"`--age <days>` — minimum account age\n"
            f"`--joined <days>` — minimum time in the server\n"
            f"`--channel #chan` — post in another channel\n"
            f"`--note <text>` — extra text in the embed\n"
            f"`--image <url>` — or **attach an image/GIF** to your message!"
        )
        emb.add_field(
            name="Examples",
            value=(
                f"```{p}gstart 30m 1 --prize Nitro\n"
                f"{p}gstart 1d12h 3 --prize $50 Gift Card --role @Member --age 30\n"
                f"{p}gstart 2d 1 --prize Steam Key --bonus @Booster=3, @VIP=2```"
            ),
            inline=False,
        )
        emb.set_footer(text="On slash commands these appear as separate options")

    elif key == "setup":
        emb.title = f"{E.SETTINGS} Setup"
        emb.description = (
            f"{LINE}\n"
            f"{E.SETTINGS} **`{p}giveaway config`**\n"
            f"└ Panel to toggle DM winners / ping on start and set the embed colour.\n\n"
            f"{E.ROLE} **`{p}gmanager role set <role>`** • **`reset`**\n"
            f"└ Let a role manage giveaways without Manage Server.\n\n"
            f"{E.PING} **`{p}gping role set <role>`** • **`reset`**\n"
            f"└ Role pinged whenever a giveaway starts."
        )
        emb.set_footer(text="Requires Manage Server")

    elif key == "bans":
        emb.title = f"{E.BAN} Giveaway bans"
        emb.description = (
            f"{LINE}\n"
            f"{E.BAN} **`{p}gban user add <user> [reason]`**\n"
            f"└ Block someone and remove them from active giveaways.\n\n"
            f"{E.SUCCESS} **`{p}gban user remove <user>`**\n"
            f"└ Let them enter again.\n\n"
            f"{E.LIST} **`{p}gban user show`**\n"
            f"└ Paginated list of everyone banned.\n\n"
            f"{E.DELETE} **`{p}reset gban`**\n"
            f"└ Unban everyone at once (asks for confirmation)."
        )
        emb.set_footer(text="Ban commands: giveaway manager • reset gban: Manage Server")

    elif key == "tips":
        emb.title = f"{E.INFO} Tips & formats"
        emb.description = (
            f"{LINE}\n"
            f"{E.TIME} **Durations**\n"
            f"`30s` `10m` `2h` `1d` `1w` — combine them: `1d12h30m`\n\n"
            f"{E.LIST} **Giveaway IDs**\n"
            f"Anywhere an `[id]` is asked you can use the giveaway number (`#12`), "
            f"a message ID, or a message link. Leave it empty to use the latest giveaway in the channel.\n\n"
            f"{E.ENTER} **Entering**\n"
            f"Members press **Enter** to join and press it again to leave. "
            f"**Participants** shows the count and their own entries.\n\n"
            f"{E.BONUS} **Bonus entries**\n"
            f"Each bonus role adds extra entries, so more roles = better odds."
        )
        emb.set_footer(text="Zippy !! good luck!")

    return emb


def build_command_help(cmd: commands.Command, p: str, color: discord.Color) -> discord.Embed:
    emb = discord.Embed(
        title=f" {p}{cmd.qualified_name}",
        description=(cmd.description or cmd.help or "No description.").split("\n")[0],
        color=color,
    )
    sig = f" {cmd.signature}" if cmd.signature else ""
    emb.add_field(name="Usage", value=f"```{p}{cmd.qualified_name}{sig}```", inline=False)
    if cmd.aliases:
        emb.add_field(name="Aliases", value=" ".join(f"`{p}{a}`" for a in cmd.aliases))
    if isinstance(cmd, commands.Group) and cmd.commands:
        subs = "\n".join(f"`{p}{c.qualified_name}`" for c in sorted(cmd.commands, key=lambda c: c.name) if not c.hidden)
        emb.add_field(name="Subcommands", value=subs, inline=False)
    return emb


class HelpView(OwnerOnlyView):
    def __init__(self, bot, owner_id: int, prefix: str, color: discord.Color):
        super().__init__(timeout=180)
        self.bot, self.owner_id, self.prefix, self.color = bot, owner_id, prefix, color
        self.message: Optional[discord.Message] = None
        self.select = discord.ui.Select(
            placeholder=" Choose a category…",
            options=[
                discord.SelectOption(label=label, value=key, description=desc, emoji=_e(emoji))
                for key, label, desc, emoji in CATEGORIES
            ],
        )
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def on_select(self, interaction: discord.Interaction):
        key = self.select.values[0]
        await interaction.response.edit_message(
            embed=build_page(key, self.prefix, self.bot, self.color), view=self)

    @discord.ui.button(label="Home", emoji=_e(E.GIVEAWAY), style=discord.ButtonStyle.primary)
    async def home(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(
            embed=build_page("home", self.prefix, self.bot, self.color), view=self)

    async def on_timeout(self):
        for c in self.children:
            c.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="help", aliases=["h", "commands"], description="Show Zippy's commands")
    @app_commands.describe(command="A command to get details about, e.g. gstart")
    async def help(self, ctx: commands.Context, *, command: Optional[str] = None):
        p = ctx.clean_prefix
        color = await self.bot.gm.color(ctx.guild.id) if ctx.guild else discord.Color(config.DEFAULT_COLOR)

        if command:
            cmd = self.bot.get_command(command.strip().lstrip(p).lower())
            if cmd is None or cmd.hidden:
                return await ctx.send(
                    embed=discord.Embed(description=f"{E.ERROR} No command called `{command}`. Try `{p}help`.", color=0xED4245),
                    ephemeral=True,
                )
            return await ctx.send(embed=build_command_help(cmd, p, color))

        view = HelpView(self.bot, ctx.author.id, p, color)
        view.message = await ctx.send(embed=build_page("home", p, self.bot, color), view=view)

    @help.autocomplete("command")
    async def help_autocomplete(self, interaction: discord.Interaction, current: str):
        names = sorted(c.qualified_name for c in self.bot.walk_commands() if not c.hidden and c.name != "help")
        return [app_commands.Choice(name=n, value=n) for n in names if current.lower() in n.lower()][:25]


async def setup(bot):
    await bot.add_cog(Help(bot))
