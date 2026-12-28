from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, TYPE_CHECKING

import discord
from discord.ext import commands

from core import checks
from core.models import getLogger, PermissionLevel

from .core.models import AnnouncementModel, AnnouncementType
from .core.views import AnnouncementView


if TYPE_CHECKING:
    from bot import ModmailBot


info_json = Path(__file__).parent.resolve() / "info.json"
with open(info_json, encoding="utf-8") as f:
    __plugin_info__ = json.loads(f.read())

__version__ = __plugin_info__["version"]
__description__ = "\n".join(__plugin_info__["description"]).format(__version__)


logger = getLogger(__name__)

news_channel_hyperlink = (
    "[announcement](https://support.discord.com/hc/en-us/articles/360032008192-Announcement-Channels)"
)
type_desc = (
    "Choose a type of announcement.\n\n"
    "__**Available types:**__\n"
    "- **Plain** : Plain text announcement.\n"
    "- **Embed** : Embedded announcement. Image and thumbnail image are also supported.\n"
)
embed_desc = (
    "Click the `Edit` button below to set/edit the embed values.\n\n"
    "__**Available fields:**__\n"
    "- **Description** : The content of the announcement. Must not exceed 4000 characters.\n"
    "- **Thumbnail URL** : URL of the image shown at the top right of the embed.\n"
    "- **Image URL** : URL of the large image shown at the bottom of the embed.\n"
    "- **Color** : The color code of the embed. If not specified, falls back to the bot main color. "
    "Accepted formats include `#fff`, `#ffffff`, `0xffffff`, and `rgb(255, 255, 255)`.\n"
)
plain_desc = "Click the `Edit` button below to set/edit the content.\n"
mention_desc = (
    "If nothing is selected, the announcement will be posted without a mention.\n"
    "Choose `Others` in the first dropdown to select users or roles in the second dropdown.\n"
)
channel_desc = (
    "Choose the destination channel. If nothing is selected, the announcement will be posted "
    "in the current channel.\n"
    f"Announcements posted in {news_channel_hyperlink} channels can be published to following channels.\n"
)


class Announcement(commands.Cog):
    __doc__ = __description__

    def __init__(self, bot: ModmailBot):
        self.bot: ModmailBot = bot

    @commands.group(invoke_without_command=True)
    @checks.has_permissions(PermissionLevel.ADMINISTRATOR)
    async def announce(self, ctx: commands.Context):
        """
        Create an announcement using the interactive creation panel.
        """
        announcement = AnnouncementModel(ctx)
        sessions = [
            ("type", type_desc),
            ("embed", embed_desc),
            ("plain", plain_desc),
            ("mention", mention_desc),
            ("channel", channel_desc),
            ("publish", None),
        ]
        view = AnnouncementView(ctx, announcement, input_sessions=sessions)
        await view.create_base()

        await view.wait(input_event=True)
        if not announcement.is_ready():
            return

        await announcement.send()

        if announcement.channel == ctx.channel:
            view.stop()
            try:
                await ctx.message.delete()
            except discord.Forbidden:
                logger.warning(f"Missing `Manage Messages` permission in {ctx.channel} channel.")
            try:
                await view.message.delete()
            except discord.Forbidden:
                logger.warning(f"Missing `Manage Messages` permission in {ctx.channel} channel.")
            return

        embed = view.message.embeds[0]
        description = f"Announcement has been posted in {announcement.channel.mention}.\n\n"
        is_news_channel = announcement.channel.type == discord.ChannelType.news
        if is_news_channel:
            description += "Would you like to publish this announcement?\n\n"
            view.fill_items(confirmation=True)
        else:
            view.stop()

        embed.description = description
        await view.message.edit(embed=embed, view=view if is_news_channel else None)

        if not is_news_channel:
            return

        await view.wait()
        hyperlink = f"[announcement]({announcement.message.jump_url})"
        if view.confirmed is True:
            await announcement.publish()
            embed.description = (
                f"Successfully published this {hyperlink} to all channels following this announcement channel.\n\n"
            )
        else:
            if view.confirmed is False:
                description = f"To manually publish this {hyperlink}, use command:"
            else:
                description = (
                    f"Publishing was not confirmed before the panel timed out. "
                    f"To publish this {hyperlink} manually, use command:"
                )
            embed.description = (
                f"{description}\n"
                f"```\n{ctx.prefix}publish {announcement.channel.id}-{announcement.message.id}\n```"
            )

        await view.message.edit(embed=embed, view=None)

    @announce.command(name="quick")
    @checks.has_permissions(PermissionLevel.ADMINISTRATOR)
    async def announce_quick(self, ctx: commands.Context, channel: discord.TextChannel, *, content: str):
        """
        Create a quick plain-text announcement.

        `channel` may be a channel ID, mention, or name.
        """
        announcement = AnnouncementModel(
            ctx,
            channel,
            type=AnnouncementType.PLAIN,
            content=content,
        )
        await announcement.send()

    @commands.command(
        help=(
            "Publish a message from an announcement channel to all channels following it.\n\n"
            "`message` may be a message ID, a `channel_id-message_id` pair, or a message link.\n\n"
            "__**Notes:**__\n"
            "- A message ID without a channel ID or message link is looked up in the current channel.\n"
            f"- Only messages in {news_channel_hyperlink} channels can be published."
        ),
    )
    @checks.has_permissions(PermissionLevel.ADMINISTRATOR)
    async def publish(self, ctx: commands.Context, *, message: discord.Message):
        """Publish a message from an announcement channel."""
        channel = message.channel
        if channel.type != discord.ChannelType.news:
            raise commands.BadArgument(f"Channel {channel.mention} is not an announcement channel.")
        if message.flags.crossposted:
            raise commands.BadArgument(f"Message `{message.id}` is already published.")

        await message.publish()
        embed = discord.Embed(
            description=f"Successfully published this [message]({message.jump_url}) to all following servers.",
            color=self.bot.main_color,
        )
        await ctx.reply(embed=embed)


async def setup(bot: ModmailBot) -> None:
    await bot.add_cog(Announcement(bot))
