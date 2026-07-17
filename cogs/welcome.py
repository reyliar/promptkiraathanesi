import discord
from discord.ext import commands


class PremiumWelcomeView(discord.ui.View):
    def __init__(self, guild_id: int, rules_channel_id: int):
        super().__init__(timeout=None)
        self.add_item(
            discord.ui.Button(
                label="Kuralları Oku",
                emoji="\U0001F4DC",
                style=discord.ButtonStyle.link,
                url=f"https://discord.com/channels/{guild_id}/{rules_channel_id}",
            )
        )


class Welcome(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.WELCOME_CHANNEL_ID = 1519246449739567197
        self.RULES_CHANNEL_ID = 1519246458157666415

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        channel = self.bot.get_channel(self.WELCOME_CHANNEL_ID)
        if not channel:
            try:
                channel = await self.bot.fetch_channel(self.WELCOME_CHANNEL_ID)
            except Exception:
                return

        embed = discord.Embed(
            title="<:coquette:1498397590138523758>",
            description=(
                f"## {member.guild.name} Sunucusuna Hoş Geldiniz\n\n"
                f"Merhaba {member.mention}, aramıza katılmana çok sevindik! "
                f"Sen bizim **{member.guild.member_count}. üyemizsin**.\n\n"
                f"**Başlangıç:** Lütfen aşağıdaki butona tıklayarak sunucu kurallarımızı okuduğundan emin ol."
            ),
            color=0x0F172A,
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(
            text=f"Kullanıcı ID: {member.id} • Topluluğumuza hoş geldin!",
            icon_url=member.guild.icon.url if member.guild.icon else None,
        )
        embed.timestamp = discord.utils.utcnow()

        view = PremiumWelcomeView(
            guild_id=member.guild.id,
            rules_channel_id=self.RULES_CHANNEL_ID,
        )

        try:
            await channel.send(content=member.mention, embed=embed, view=view)
        except discord.Forbidden:
            print(f"Error: Missing permissions to send messages in {channel.name}")


def setup(bot):
    bot.add_cog(Welcome(bot))
