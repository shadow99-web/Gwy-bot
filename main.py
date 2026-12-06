import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

import config
from database import Database
from manager import GiveawayManager
from utils import NotGiveawayManager, err

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("giveaway")

EXTENSIONS = ("cogs.giveaways", "cogs.settings", "cogs.help")


class GiveawayBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True   # prefix commands
        intents.members = True           # role/age checks & winner validation
        super().__init__(
            command_prefix=commands.when_mentioned_or(config.PREFIX),
            intents=intents,
            case_insensitive=True,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
            activity=discord.Activity(type=discord.ActivityType.watching, name="giveaways 🎉"),
        )
        self.db = Database(config.DB_PATH)
        self.gm = GiveawayManager(self)

    async def setup_hook(self):
        await self.db.connect()
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        if config.SYNC_ON_START:
            synced = await self.tree.sync()
            log.info("Synced %d slash commands", len(synced))

    async def close(self):
        await self.db.close()
        await super().close()

    async def on_ready(self):
        log.info("Logged in as %s (%s)", self.user, self.user.id)
        log.info("PREFIX=%r | message_content intent=%s", config.PREFIX, self.intents.message_content)

    async def on_message(self, message):
        if not message.author.bot:
            print("MSG:", repr(message.content))
        await self.process_commands(message)

    async def on_command_error(self, ctx: commands.Context, error: Exception):
        while isinstance(error, (commands.CommandInvokeError, commands.HybridCommandError,
                                 app_commands.CommandInvokeError)):
            error = error.original

        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, NotGiveawayManager):
            msg = "You need **Manage Server** or the giveaway manager role to do that."
        elif isinstance(error, commands.MissingPermissions):
            msg = "You're missing permissions: " + ", ".join(f"`{p.replace('_', ' ').title()}`" for p in error.missing_permissions)
        elif isinstance(error, commands.BotMissingPermissions):
            msg = "I'm missing permissions: " + ", ".join(f"`{p.replace('_', ' ').title()}`" for p in error.missing_permissions)
        elif isinstance(error, commands.NoPrivateMessage):
            msg = "This command only works in servers."
        elif isinstance(error, commands.NotOwner):
            return
        elif isinstance(error, commands.MissingRequiredFlag):
            msg = f"Missing required option `--{error.flag.name}`."
        elif isinstance(error, commands.MissingRequiredArgument):
            msg = f"Missing `{error.param.name}`.\nUsage: `{ctx.clean_prefix}{ctx.command.qualified_name} {ctx.command.signature}`"
        elif isinstance(error, commands.BadArgument):
            msg = str(error)
        elif isinstance(error, commands.CommandOnCooldown):
            msg = f"Slow down! Try again in {error.retry_after:.1f}s."
        else:
            log.error("Unhandled error in %s", ctx.command, exc_info=error)
            msg = "Something went wrong. Please try again."

        try:
            await ctx.send(embed=err(msg), ephemeral=True)
        except discord.HTTPException:
            pass


async def main():
    if not config.TOKEN:
        raise SystemExit("Set DISCORD_TOKEN in your .env file.")
    async with GiveawayBot() as bot:
        await bot.start(config.TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
