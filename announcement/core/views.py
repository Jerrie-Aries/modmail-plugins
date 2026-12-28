from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING

import discord
from discord import ButtonStyle, Interaction, TextStyle, ui
from discord.ext import commands
from discord.utils import MISSING

from .models import AnnouncementType


if TYPE_CHECKING:
    from ..announcement import Announcement as AnnouncementCog
    from .models import AnnouncementModel


_short_length = 256
_long_length = 4000

embed_modal_payload = {
    "description": {
        "label": "Announcement",
        "style": TextStyle.long,
        "max_length": _long_length,
    },
    "thumbnail_url": {
        "label": "Thumbnail URL",
        "required": False,
        "max_length": _short_length,
    },
    "image_url": {
        "label": "Image URL",
        "required": False,
        "max_length": _short_length,
    },
    "color": {
        "label": "Embed color",
        "required": False,
        "max_length": 20,
    },
}


class AnnouncementTextInput(ui.TextInput):
    def __init__(self, name: str, **kwargs):
        self.name: str = name
        super().__init__(**kwargs)


class AnnouncementModal(ui.Modal):
    children: List[AnnouncementTextInput]

    def __init__(self, view: AnnouncementView, options: Dict[str, Any]):
        super().__init__(title="Announcement")
        self.view = view
        self.view.modals.append(self)
        for key, value in options.items():
            self.add_item(AnnouncementTextInput(key, **value))

    async def on_submit(self, interaction: Interaction) -> None:
        for child in self.children:
            self.view.inputs[child.name]["default"] = child.value

        self.stop()
        await self.view.on_modal_submit(interaction)


class AnnouncementView(ui.View):
    """Interactive, multi-step announcement creation panel."""

    def __init__(
        self,
        ctx: commands.Context,
        announcement: AnnouncementModel,
        *,
        input_sessions: List[Tuple[str, Optional[str]]],
        timeout: float = 600.0,
    ):
        super().__init__(timeout=timeout)

        # Build components here rather than decorating every callback on the
        # View class. Only the controls for the current stage are added.
        self.type_select = ui.Select(
            placeholder="Choose a type",
            options=[
                discord.SelectOption(label="Plain", description="Plain text announcement.", value="plain"),
                discord.SelectOption(
                    label="Embed", description="Embedded announcement with optional images.", value="embed"
                ),
            ],
            row=0,
        )
        self.type_select.callback = self._handle_type_select

        self.mention_select = ui.Select(
            placeholder="Select mention",
            options=[
                discord.SelectOption(label="@here", description="Mention @here."),
                discord.SelectOption(label="@everyone", description="Mention @everyone."),
                discord.SelectOption(label="Others", description="Mention users or roles."),
            ],
            row=0,
        )
        self.mention_select.callback = self._handle_mention_select

        self.mentionable_select = ui.MentionableSelect(
            placeholder="Other mentions",
            row=1,
            min_values=0,
            max_values=25,
            disabled=True,
        )
        self.mentionable_select.callback = self._handle_mentionable_select

        self.channel_select = ui.ChannelSelect(
            placeholder="Select a channel",
            channel_types=[discord.ChannelType.news, discord.ChannelType.text],
        )
        self.channel_select.callback = self._handle_channel_select

        self._button_next_or_post = ui.Button(label="...")
        self._button_next_or_post.callback = self._handle_next_or_post

        self._button_edit = ui.Button(label="Edit", style=ButtonStyle.grey)
        self._button_edit.callback = self._handle_edit

        self._button_preview = ui.Button(label="Preview", style=ButtonStyle.grey)
        self._button_preview.callback = self._handle_preview

        self._button_cancel = ui.Button(label="Cancel", style=ButtonStyle.red)
        self._button_cancel.callback = self._handle_cancel

        self._button_yes = ui.Button(label="Yes", style=ButtonStyle.green)
        self._button_yes.callback = self._handle_yes

        self._button_no = ui.Button(label="No", style=ButtonStyle.red)
        self._button_no.callback = self._handle_no

        self.ctx: commands.Context = ctx
        self.cog: AnnouncementCog = ctx.cog
        self.user: discord.Member = ctx.author
        self.announcement: AnnouncementModel = announcement
        self.input_sessions = input_sessions
        self.index = 0
        self.message: discord.Message = MISSING
        self.confirmed: Optional[bool] = None
        self._underlying_modals: List[AnnouncementModal] = []
        self.inputs: Dict[str, Any] = {}

    @property
    def modals(self) -> List[AnnouncementModal]:
        return self._underlying_modals

    @property
    def session_description(self) -> Optional[str]:
        return self.input_sessions[self.index][1]

    @property
    def current(self) -> str:
        return self.input_sessions[self.index][0]

    def fill_items(self, *, post: bool = False, confirmation: bool = False) -> None:
        self.clear_items()

        if confirmation:
            self.add_item(self._button_yes)
            self.add_item(self._button_no)
            return

        if self.current == "type":
            self.add_item(self.type_select)
        elif self.current == "mention":
            self.mentionable_select.disabled = True
            self.add_item(self.mention_select)
            self.add_item(self.mentionable_select)
        elif self.current == "channel":
            self.add_item(self.channel_select)

        if post:
            self._button_next_or_post.label = "Post"
            self._button_next_or_post.style = ButtonStyle.green
        else:
            self._button_next_or_post.label = "Next"
            self._button_next_or_post.style = ButtonStyle.blurple

        self.add_item(self._button_next_or_post)
        self.add_item(self._button_edit)
        self.add_item(self._button_preview)
        self.add_item(self._button_cancel)
        self.refresh()

    def refresh(self) -> None:
        for child in self.children:
            if not isinstance(child, ui.Button):
                continue
            label = child.label.lower()
            if label == "cancel":
                continue
            if self.announcement.type is MISSING:
                child.disabled = True
            elif label == "edit":
                child.disabled = self.current not in ("plain", "embed")
            elif label in ("next", "post", "preview"):
                child.disabled = not self.announcement.ready

    async def create_base(self) -> None:
        """Create the panel message and attach the first set of components."""
        if self.message is not MISSING:
            raise RuntimeError("The base message already exists.")

        self.fill_items()
        embed = discord.Embed(
            title="Announcement Creation Panel",
            description=self.session_description,
            color=self.ctx.bot.main_color,
        )
        self.message = await self.ctx.send(embed=embed, view=self)

    def _populate_base_inputs(self) -> None:
        if self.announcement.type.name == "EMBED":
            self.inputs = deepcopy(embed_modal_payload)
        else:
            self.inputs = {
                "content": {
                    "label": "Content",
                    "default": None,
                    "style": TextStyle.long,
                    "max_length": _long_length,
                }
            }

    def _resolve_unused_sessions(self) -> None:
        if self.announcement.type.name == "EMBED":
            self.input_sessions = [session for session in self.input_sessions if session[0] != "plain"]
        elif self.announcement.type.name == "PLAIN":
            self.input_sessions = [
                session for session in self.input_sessions if session[0] not in ("embed", "mention")
            ]
        else:
            raise TypeError(f"Invalid announcement type: {self.announcement.type!r}")

    async def _action_next(self, interaction: Interaction) -> None:
        """Advance to the next configuration step."""
        self.index += 1
        self.inputs.clear()
        self.clear_items()

        if self.current in ("embed", "plain"):
            self._populate_base_inputs()
            description = f"__**{self.current.title()}:**__\n"
        elif self.current == "mention":
            description = "__**Select mentions:**__\n"
        elif self.current == "channel":
            description = "__**Select a channel:**__\n"
        else:
            raise ValueError(f"Invalid session in _action_next: {self.current!r}")

        description += f"{self.session_description or ''}\n"
        embed = self.message.embeds[0]
        embed.description = description
        self.fill_items(post=self.current == "channel")
        await self.update_view(interaction)

    async def _handle_type_select(self, interaction: Interaction) -> None:
        self.announcement.type = AnnouncementType.from_value(self.type_select.values[0])
        self._resolve_unused_sessions()
        await self._action_next(interaction)

    async def _handle_mention_select(self, interaction: Interaction) -> None:
        value = self.mention_select.values[0]
        if value in ("@here", "@everyone"):
            self.mentionable_select.disabled = True
            self.announcement.content = value
        else:
            self.mentionable_select.disabled = False
            self.announcement.content = MISSING
        await self.update_view(interaction)

    async def _handle_mentionable_select(self, interaction: Interaction) -> None:
        self.announcement.content = ", ".join(
            value.mention for value in self.mentionable_select.values
        ) or MISSING
        await interaction.response.defer()

    async def _handle_channel_select(self, interaction: Interaction) -> None:
        selected = self.channel_select.values[0]
        self.announcement.channel = selected.resolve() or await selected.fetch()
        await interaction.response.defer()

    async def _handle_next_or_post(self, interaction: Interaction) -> None:
        if self._button_next_or_post.label == "Post":
            await interaction.response.defer()
            self.clear_items()
            self.announcement.submit()
        else:
            await self._action_next(interaction)

    async def _handle_edit(self, interaction: Interaction) -> None:
        modal = AnnouncementModal(self, self.inputs)
        await interaction.response.send_modal(modal)

    async def _handle_preview(self, interaction: Interaction) -> None:
        try:
            await interaction.response.send_message(ephemeral=True, **self.announcement.send_params())
        except discord.HTTPException as exc:
            error = f"**Error:**\n\x60\x60\x60py\n{type(exc).__name__}: {exc}\n\x60\x60\x60"
            if interaction.response.is_done():
                await interaction.followup.send(error, ephemeral=True)
            else:
                await interaction.response.send_message(error, ephemeral=True)

    async def _handle_cancel(self, interaction: Interaction) -> None:
        self.announcement.cancel()
        self.disable_and_stop()
        await interaction.response.edit_message(view=self)

    async def _handle_yes(self, interaction: Interaction) -> None:
        await interaction.response.defer()
        self.confirmed = True
        self.disable_and_stop()

    async def _handle_no(self, interaction: Interaction) -> None:
        await interaction.response.defer()
        self.confirmed = False
        self.disable_and_stop()

    async def interaction_check(self, interaction: Interaction) -> bool:
        if self.user.id == interaction.user.id:
            return True
        await interaction.response.send_message(
            "This panel cannot be controlled by you!",
            ephemeral=True,
        )
        return False

    async def on_modal_submit(self, interaction: Interaction) -> None:
        errors = []
        if self.announcement.type.name == "EMBED":
            kwargs = {key: self.inputs[key].get("default") for key in embed_modal_payload}
            try:
                self.announcement.create_embed(**kwargs)
            except (TypeError, ValueError, discord.HTTPException) as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
        else:
            self.announcement.content = self.inputs["content"].get("default")
            if not self.announcement.content or not self.announcement.content.strip():
                errors.append("Announcement content cannot be empty.")

        if errors:
            self.announcement.ready = False
            error_embed = discord.Embed(
                title="__Errors__",
                color=self.ctx.bot.error_color,
                description="\n".join(f"{number}. {error}" for number, error in enumerate(errors, start=1)),
            )
            await interaction.response.send_message(embed=error_embed, ephemeral=True)
            await self.update_view()
            return

        self.announcement.ready = True
        await self.update_view(interaction)

    async def wait(self, *, input_event: bool = False) -> None:
        if input_event:
            await self.announcement.wait()
        else:
            await super().wait()

    async def update_view(self, interaction: Optional[Interaction] = None) -> None:
        """Refresh the components and update the panel message."""
        self.refresh()
        if interaction is not None and not interaction.response.is_done():
            await interaction.response.edit_message(embed=self.message.embeds[0], view=self)
        else:
            await self.message.edit(embed=self.message.embeds[0], view=self)

    def disable_and_stop(self) -> None:
        for child in self.children:
            child.disabled = True
        for modal in self.modals:
            if not modal.is_finished():
                modal.stop()
        if not self.is_finished():
            self.stop()

    async def on_timeout(self) -> None:
        if not self.announcement.event.is_set():
            self.announcement.cancel()
        self.disable_and_stop()
        if self.message is not MISSING:
            await self.message.edit(view=self)
