import asyncio

from enum import Enum
from typing import Any, Dict

import discord
from discord.ext import commands
from discord.utils import MISSING


def _color_converter(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        pass
    try:
        return int(discord.Color.from_str(value))
    except ValueError:
        raise ValueError(f"`{value}` is unknown color format.")


class AnnouncementType(Enum):
    # NORMAL is retained as an alias for compatibility with the existing view.
    PLAIN = "plain"
    NORMAL = "plain"
    EMBED = "embed"
    INVALID = "invalid"

    @classmethod
    def from_value(cls, value: str) -> "AnnouncementType":
        """
        Instantiate this class from a string matching an enum member.

        "normal" is accepted as the previous name for plain-text announcements.
        Unknown values return AnnouncementType.INVALID.
        """
        if value == "normal":
            value = "plain"
        try:
            return cls(value)
        except ValueError:
            return cls.INVALID

    @property
    def value(self) -> str:
        """The value of the Enum member."""
        return self._value_


class AnnouncementModel:
    """Represents an announcement while it is being configured and sent."""

    def __init__(
        self,
        ctx: commands.Context,
        channel: discord.TextChannel = MISSING,
        *,
        type: AnnouncementType = MISSING,
        content: str = MISSING,
        embed: discord.Embed = MISSING,
    ):
        self.ctx: commands.Context = ctx
        self.channel: discord.TextChannel = channel
        self.type: AnnouncementType = type
        self.content: str = content
        self.embed: discord.Embed = embed
        self.message: discord.Message = MISSING

        self.event: asyncio.Event = asyncio.Event()
        self.ready: bool = False
        self._posted: bool = False

    @property
    def posted(self) -> bool:
        """Whether the creation workflow has been submitted."""
        return self._posted

    @posted.setter
    def posted(self, flag: bool) -> None:
        self._posted = flag
        if not flag:
            self.ready = False
        self.event.set()

    def is_ready(self) -> bool:
        """Return whether the user submitted a valid announcement."""
        return self.ready and self.event.is_set()

    def submit(self) -> None:
        """Submit the creation workflow and wake any coroutine waiting for it."""
        self.posted = True

    def cancel(self) -> None:
        """Cancel the creation workflow and wake any coroutine waiting for it."""
        self.ready = False
        self.posted = False

    async def wait(self) -> None:
        """Wait until the creation workflow is submitted or cancelled."""
        await self.event.wait()

    async def resolve_mentions(self) -> None:
        if not self.content:
            return

        ret = []
        for argument in self.content.split():
            if argument in ("@here", "@everyone"):
                ret.append(argument)
                continue

            try:
                user_or_role = await commands.RoleConverter().convert(self.ctx, argument)
            except commands.BadArgument:
                try:
                    user_or_role = await commands.MemberConverter().convert(self.ctx, argument)
                except commands.BadArgument:
                    raise commands.BadArgument(f"Unable to convert {argument} to user or role mention.")

            ret.append(user_or_role.mention)

        self.content = ", ".join(ret) if ret else None

    def create_embed(
        self,
        *,
        description: str = MISSING,
        color: str = MISSING,
        thumbnail_url: str = MISSING,
        image_url: str = MISSING,
    ) -> discord.Embed:
        """Create and store the announcement embed."""
        if not color:
            color = self.ctx.bot.main_color
        else:
            color = _color_converter(color)

        if description is MISSING:
            description = None

        embed = discord.Embed(description=description, color=color, timestamp=discord.utils.utcnow())
        author = self.ctx.author
        embed.set_author(name=str(author), icon_url=author.display_avatar)
        if thumbnail_url and thumbnail_url is not MISSING:
            embed.set_thumbnail(url=thumbnail_url)
        if image_url and image_url is not MISSING:
            embed.set_image(url=image_url)
        embed.set_footer(text="Announcement", icon_url=self.ctx.guild.icon)
        self.embed = embed
        return embed

    def send_params(self) -> Dict[str, Any]:
        """Return the keyword arguments used to send or preview the announcement."""
        params = {}
        if self.embed is not MISSING and self.embed is not None:
            params["embed"] = self.embed
        if self.content is not MISSING and self.content:
            params["content"] = self.content
        return params

    async def send(self) -> None:
        """Send the announcement without changing the creation-workflow state."""
        if self.channel is MISSING or self.channel is None:
            self.channel = self.ctx.channel
        self.message = await self.channel.send(**self.send_params())

    async def post(self) -> None:
        """Compatibility wrapper for the previous send-and-signal workflow."""
        await self.send()
        self.posted = True

    async def publish(self) -> None:
        """
        Publish the announcement. This only works for an unpublished message
        in a Discord announcement channel.
        """
        await self.message.publish()
