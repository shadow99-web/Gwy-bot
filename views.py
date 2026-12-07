import time
from typing import Optional

import discord

import config
import emoji as E
from database import Giveaway
from utils import err, info, ok, paginate, parse_duration, warn


def _e(value: str) -> Optional[str]:
    return str(value) or None


# ── small helpers ──────────────────────────────────────────────
def ended_view(status: str = "ended") -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(
        label="Giveaway ended" if status == "ended" else "Giveaway cancelled",
        emoji=_e(E.GIVEAWAY), style=discord.ButtonStyle.secondary, disabled=True,
    ))
    return v


def link_view(url: str, label: str = "Jump to giveaway") -> discord.ui.View:
    v = discord.ui.View()
    v.add_item(discord.ui.Button(label=label, url=url, emoji=_e(E.GIVEAWAY)))
    return v


class OwnerOnlyView(discord.ui.View):
    owner_id: int

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(embed=err("This menu isn't for you."), ephemeral=True)
            return False
        return True


# ── enter / leave ──────────────────────────────────────────────
class LeaveView(discord.ui.View):
    def __init__(self, bot, gid: int, user_id: int):
        super().__init__(timeout=60)
        self.bot, self.gid, self.user_id = bot, gid, user_id

    @discord.ui.button(label="Leave giveaway", emoji=_e(E.LEAVE), style=discord.ButtonStyle.danger)
    async def leave(self, interaction: discord.Interaction, button: discord.ui.Button):
        g = await self.bot.db.get_giveaway(self.gid)
        if g is None or g.status != "active":
            return await interaction.response.edit_message(embed=err("This giveaway is no longer active."), view=None)
        await self.bot.db.remove_entry(self.gid, self.user_id)
        self.bot.gm.dirty.add(self.gid)
        await interaction.response.edit_message(embed=ok("You left the giveaway."), view=None)


class EnterView(discord.ui.View):
    """Persistent view attached to every giveaway message."""

    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Enter", emoji=_e(E.ENTER), style=discord.ButtonStyle.primary, custom_id="giveaway:enter")
    async def enter(self, interaction: discord.Interaction, button: discord.ui.Button):
        db, gm = self.bot.db, self.bot.gm
        g = await db.get_giveaway_by_message(interaction.message.id)
        if g is None or g.status != "active" or g.end_time <= time.time():
            return await interaction.response.send_message(embed=err("This giveaway is no longer active."), ephemeral=True)

        member = interaction.user
        if not isinstance(member, discord.Member):
            member = interaction.guild.get_member(member.id)
        reason = await gm.check_entry(g, member)
        if reason:
            return await interaction.response.send_message(embed=err(reason), ephemeral=True)

        if not await db.add_entry(g.id, member.id):
            return await interaction.response.send_message(
                embed=info("You're already entered. Want to leave?"),
                view=LeaveView(self.bot, g.id, member.id), ephemeral=True,
            )
        gm.dirty.add(g.id)
        weight = gm.weight(g, member)
        extra = f" You have **{weight}** entries thanks to your roles!" if weight > 1 else ""
        await interaction.response.send_message(embed=ok(f"You're in! Good luck.{extra}"), ephemeral=True)

    @discord.ui.button(label="Participants", emoji=_e(E.PARTICIPANTS), style=discord.ButtonStyle.secondary, custom_id="giveaway:info")
    async def participants(self, interaction: discord.Interaction, button: discord.ui.Button):
        db, gm = self.bot.db, self.bot.gm
        g = await db.get_giveaway_by_message(interaction.message.id)
        if g is None:
            return await interaction.response.send_message(embed=err("Giveaway not found."), ephemeral=True)
        count = await db.count_entries(g.id)
        entered = await db.has_entry(g.id, interaction.user.id)
        member = interaction.user if isinstance(interaction.user, discord.Member) else None
        lines = [f"{E.PARTICIPANTS}**Total participants:** {count}"]
        if entered and member:
            lines.append(f"{E.SUCCESS}You're entered with **{gm.weight(g, member)}** entr{'y' if gm.weight(g, member) == 1 else 'ies'}.")
        else:
            lines.append(f"{E.ERROR}You haven't entered yet.")
        await interaction.response.send_message(embed=info("\n".join(lines)), ephemeral=True)


# ── generic UI ─────────────────────────────────────────────────
class Paginator(OwnerOnlyView):
    def __init__(self, owner_id: int, pages: list[discord.Embed]):
        super().__init__(timeout=120)
        self.owner_id, self.pages, self.i = owner_id, pages, 0
        self.message: Optional[discord.Message] = None
        self.prev.emoji, self.next.emoji = _e(E.ARROW_LEFT), _e(E.ARROW_RIGHT)
        self._sync()

    def _sync(self):
        self.prev.disabled = self.i == 0
        self.next.disabled = self.i >= len(self.pages) - 1

    @property
    def current(self) -> discord.Embed:
        emb = self.pages[self.i]
        emb.set_footer(text=f"Page {self.i + 1}/{len(self.pages)}")
        return emb

    @discord.ui.button(label="Prev", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.i -= 1
        self._sync()
        await interaction.response.edit_message(embed=self.current, view=self)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.i += 1
        self._sync()
        await interaction.response.edit_message(embed=self.current, view=self)

    async def on_timeout(self):
        for c in self.children:
            c.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


async def send_pages(target, owner_id: int, pages: list[discord.Embed], **kwargs):
    """Send paginated embeds from a Context or an Interaction."""
    view = Paginator(owner_id, pages) if len(pages) > 1 else None
    if view:
        embed = view.current
    else:
        embed = pages[0]
        embed.set_footer(text="Page 1/1")
    send_kwargs = dict(embed=embed, **kwargs)
    if view:
        send_kwargs["view"] = view
    if isinstance(target, discord.Interaction):
        await target.response.send_message(**send_kwargs)
        if view:
            view.message = await target.original_response()
    else:
        msg = await target.send(**send_kwargs)
        if view:
            view.message = msg


class ConfirmView(OwnerOnlyView):
    def __init__(self, owner_id: int):
        super().__init__(timeout=30)
        self.owner_id = owner_id
        self.value: Optional[bool] = None
        self.message: Optional[discord.Message] = None

    async def _finish(self, interaction: discord.Interaction, value: bool):
        self.value = value
        text = "Working on it…" if value else "Action cancelled."
        await interaction.response.edit_message(embed=info(text), view=None)
        self.stop()

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._finish(interaction, True)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._finish(interaction, False)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(embed=info("Timed out."), view=None)
            except discord.HTTPException:
                pass


# ── /gmanage panel ─────────────────────────────────────────────
class EditModal(discord.ui.Modal, title="Edit giveaway"):
    def __init__(self, panel: "ManageView"):
        super().__init__()
        self.panel = panel
        self.prize = discord.ui.TextInput(label="Prize", default=panel.g.prize, max_length=200)
        self.winners = discord.ui.TextInput(label="Number of winners", default=str(panel.g.winner_count), max_length=2)
        self.add_item(self.prize)
        self.add_item(self.winners)

    async def on_submit(self, interaction: discord.Interaction):
        bot = self.panel.bot
        if not self.winners.value.isdigit() or not 1 <= int(self.winners.value) <= config.MAX_WINNERS:
            return await interaction.response.send_message(
                embed=err(f"Winners must be between 1 and {config.MAX_WINNERS}."), ephemeral=True)
        g = await bot.db.get_giveaway(self.panel.g.id)
        if g is None or g.status != "active":
            return await interaction.response.send_message(embed=err("Giveaway is not active."), ephemeral=True)
        await bot.db.update_giveaway(g.id, prize=self.prize.value.strip(), winner_count=int(self.winners.value))
        await bot.gm.refresh(await bot.db.get_giveaway(g.id))
        await self.panel.refresh(interaction)


class ExtendModal(discord.ui.Modal, title="Change end time"):
    def __init__(self, panel: "ManageView"):
        super().__init__()
        self.panel = panel
        self.delta = discord.ui.TextInput(label="Add/remove time (e.g. 2h, -30m)", max_length=20)
        self.add_item(self.delta)

    async def on_submit(self, interaction: discord.Interaction):
        bot = self.panel.bot
        raw = self.delta.value.strip()
        sign = -1 if raw.startswith("-") else 1
        try:
            secs = parse_duration(raw.lstrip("+-"))
        except ValueError:
            return await interaction.response.send_message(embed=err("Invalid duration. Try `2h` or `-30m`."), ephemeral=True)
        g = await bot.db.get_giveaway(self.panel.g.id)
        if g is None or g.status != "active":
            return await interaction.response.send_message(embed=err("Giveaway is not active."), ephemeral=True)
        new_end = g.end_time + sign * secs
        if new_end < time.time() + 5:
            return await interaction.response.send_message(embed=err("New end time would be in the past."), ephemeral=True)
        await bot.db.update_giveaway(g.id, end_time=new_end)
        await bot.gm.refresh(await bot.db.get_giveaway(g.id))
        await self.panel.refresh(interaction)


class RerollModal(discord.ui.Modal, title="Reroll winners"):
    def __init__(self, panel: "ManageView"):
        super().__init__()
        self.panel = panel
        self.amount = discord.ui.TextInput(label="How many new winners?", default="1", max_length=2)
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction):
        bot = self.panel.bot
        if not self.amount.value.isdigit() or not 1 <= int(self.amount.value) <= config.MAX_WINNERS:
            return await interaction.response.send_message(embed=err("Enter a valid number."), ephemeral=True)
        await interaction.response.defer()
        g = await bot.db.get_giveaway(self.panel.g.id)
        new = await bot.gm.reroll(g, int(self.amount.value))
        await self.panel.refresh(interaction)
        msg = ok(f"Rerolled: {', '.join(f'<@{u}>' for u in new)}") if new else warn("No eligible participants left to reroll.")
        await interaction.followup.send(embed=msg, ephemeral=True)


class ManageView(OwnerOnlyView):
    def __init__(self, bot, g: Giveaway, owner_id: int):
        super().__init__(timeout=300)
        self.bot, self.g, self.owner_id = bot, g, owner_id
        self.message: Optional[discord.Message] = None
        self._sync()

    def _sync(self):
        active = self.g.status == "active"
        self.end_btn.disabled = self.edit_btn.disabled = self.extend_btn.disabled = self.cancel_btn.disabled = not active
        self.reroll_btn.disabled = self.g.status != "ended"

    async def refresh(self, interaction: discord.Interaction):
        self.g = await self.bot.db.get_giveaway(self.g.id)
        self._sync()
        embed = await self.bot.gm.panel_embed(self.g)
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=embed, view=self)
        else:
            await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="End now", emoji=_e(E.END), style=discord.ButtonStyle.danger)
    async def end_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        g = await self.bot.db.get_giveaway(self.g.id)
        if g and g.status == "active":
            await self.bot.gm.end_giveaway(g)
        await self.refresh(interaction)

    @discord.ui.button(label="Reroll", emoji=_e(E.REROLL), style=discord.ButtonStyle.primary)
    async def reroll_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RerollModal(self))

    @discord.ui.button(label="Edit", emoji=_e(E.EDIT), style=discord.ButtonStyle.secondary)
    async def edit_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(EditModal(self))

    @discord.ui.button(label="Time", emoji=_e(E.EXTEND), style=discord.ButtonStyle.secondary)
    async def extend_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ExtendModal(self))

    @discord.ui.button(label="Entries", emoji=_e(E.LIST), style=discord.ButtonStyle.secondary)
    async def entries_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        uids = await self.bot.db.get_entries(self.g.id)
        if not uids:
            return await interaction.response.send_message(embed=err("No entries yet."), ephemeral=True)
        lines = [f"`{i}.` <@{u}>" for i, u in enumerate(uids, 1)]
        pages = paginate(lines, per_page=20, title=f"{E.PARTICIPANTS}Entries ({len(uids)})")
        await send_pages(interaction, interaction.user.id, pages, ephemeral=True)

    @discord.ui.button(label="Cancel giveaway", emoji=_e(E.DELETE), style=discord.ButtonStyle.danger, row=1)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        cv = ConfirmView(interaction.user.id)
        await interaction.response.send_message(
            embed=warn("Cancel this giveaway? No winners will be picked."), view=cv, ephemeral=True)
        await cv.wait()
        if cv.value:
            g = await self.bot.db.get_giveaway(self.g.id)
            if g and g.status == "active":
                await self.bot.gm.cancel(g)
            self.g = await self.bot.db.get_giveaway(self.g.id)
            self._sync()
            if self.message:
                try:
                    await self.message.edit(embed=await self.bot.gm.panel_embed(self.g), view=self)
                except discord.HTTPException:
                    pass

    async def on_timeout(self):
        for c in self.children:
            c.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class GiveawayPicker(OwnerOnlyView):
    """Select menu shown by `gmanage` when no giveaway is specified."""

    def __init__(self, bot, owner_id: int, giveaways: list[Giveaway]):
        super().__init__(timeout=120)
        self.bot, self.owner_id = bot, owner_id
        options = [
            discord.SelectOption(
                label=f"#{g.id} {g.prize}"[:100],
                description=("Active" if g.status == "active" else g.status.title()),
                value=str(g.id),
            )
            for g in giveaways[:25]
        ]
        select = discord.ui.Select(placeholder="Choose a giveaway…", options=options)
        select.callback = self.on_select
        self.add_item(select)

    async def on_select(self, interaction: discord.Interaction):
        g = await self.bot.db.get_giveaway(int(interaction.data["values"][0]))
        if g is None:
            return await interaction.response.send_message(embed=err("Giveaway not found."), ephemeral=True)
        view = ManageView(self.bot, g, self.owner_id)
        view.message = interaction.message
        await interaction.response.edit_message(embed=await self.bot.gm.panel_embed(g), view=view)
        self.stop()


# ── giveaway config panel ──────────────────────────────────────
class ColorModal(discord.ui.Modal, title="Embed colour"):
    def __init__(self, panel: "ConfigView"):
        super().__init__()
        self.panel = panel
        self.value = discord.ui.TextInput(label="Hex colour (e.g. #FF66AA)", min_length=6, max_length=7)
        self.add_item(self.value)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            colour = int(self.value.value.strip().lstrip("#"), 16)
            if not 0 <= colour <= 0xFFFFFF:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message(embed=err("Invalid hex colour."), ephemeral=True)
        self.panel.settings["embed_color"] = colour
        await self.panel.bot.db.set_setting(self.panel.guild.id, "embed_color", colour)
        await self.panel.refresh(interaction)


class ConfigView(OwnerOnlyView):
    def __init__(self, bot, owner_id: int, guild: discord.Guild, settings: dict):
        super().__init__(timeout=180)
        self.bot, self.owner_id, self.guild, self.settings = bot, owner_id, guild, settings
        self._sync()

    def _sync(self):
        for btn, key, label in ((self.dm_btn, "dm_winners", "DM winners"), (self.ping_btn, "ping_on_start", "Ping on start")):
            on = bool(self.settings[key])
            btn.label = f"{label}: {'On' if on else 'Off'}"
            btn.style = discord.ButtonStyle.success if on else discord.ButtonStyle.secondary

    async def refresh(self, interaction: discord.Interaction):
        self._sync()
        embed = await self.bot.gm.config_embed(self.guild, self.settings)
        await interaction.response.edit_message(embed=embed, view=self)

    async def _toggle(self, interaction: discord.Interaction, key: str):
        self.settings[key] = 0 if self.settings[key] else 1
        await self.bot.db.set_setting(self.guild.id, key, self.settings[key])
        await self.refresh(interaction)

    @discord.ui.button(label="DM winners")
    async def dm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._toggle(interaction, "dm_winners")

    @discord.ui.button(label="Ping on start")
    async def ping_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._toggle(interaction, "ping_on_start")

    @discord.ui.button(label="Set colour", style=discord.ButtonStyle.primary, row=1)
    async def color_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ColorModal(self))

    @discord.ui.button(label="Reset colour", style=discord.ButtonStyle.secondary, row=1)
    async def reset_color_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.settings["embed_color"] = None
        await self.bot.db.set_setting(self.guild.id, "embed_color", None)
        await self.refresh(interaction)
