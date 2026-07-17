import discord
from discord.ext import commands
from discord import option


class EmojiAdd(commands.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @discord.slash_command(
        name="add-emoji",
        description="Sunucuya yeni bir emoji ekler."
    )
    @option("name", str, description="Emojinin adı")
    @option("file", discord.Attachment, description="Emoji resmi (png, jpg, gif)")
    async def add_emoji(
        self,
        ctx: discord.ApplicationContext,
        name: str,
        file: discord.Attachment
    ):
        # Guild check
        if ctx.guild is None:
            await ctx.respond(
                "❌ Bu komut sadece bir sunucu içinde kullanılabilir.",
                ephemeral=True
            )
            return

        # Permission check
        if not ctx.author.guild_permissions.manage_emojis_and_stickers:
            await ctx.respond(
                "❌ Bu komutu kullanmak için `Emojileri ve Çıkartmaları Yönet` yetkisine ihtiyacınız var.",
                ephemeral=True
            )
            return

        await ctx.defer()

        try:
            emoji_bytes = await file.read()

            new_emoji = await ctx.guild.create_custom_emoji(
                name=name,
                image=emoji_bytes,
                reason=f"{ctx.author} tarafından eklendi"
            )

            embed = discord.Embed(
                title="✅ Emoji Başarıyla Eklendi",
                description=f"{new_emoji} sunucuya eklendi!",
                color=discord.Color.green()
            )

            embed.add_field(name="İsim", value=name, inline=True)
            embed.add_field(name="Ekleyen", value=ctx.author.mention, inline=True)
            embed.set_thumbnail(url=new_emoji.url)

            await ctx.followup.send(embed=embed)

        except discord.HTTPException as e:
            embed = discord.Embed(
                title="❌ Emoji Eklenemedi",
                description=f"Bir hata oluştu:\n```{e}```",
                color=discord.Color.red()
            )
            await ctx.followup.send(embed=embed)

    @discord.slash_command(
        name="remove-emoji",
        description="Sunucudan bir emojiyi kaldırır."
    )
    @option("emoji", str, description="Kaldırılacak emoji (:emoji_adi: veya emoji ID'si)")
    async def remove_emoji(
        self,
        ctx: discord.ApplicationContext,
        emoji: str
    ):
        # Guild check
        if ctx.guild is None:
            await ctx.respond(
                "❌ Bu komut sadece bir sunucu içinde kullanılabilir.",
                ephemeral=True
            )
            return

        # Permission check
        if not ctx.author.guild_permissions.manage_emojis_and_stickers:
            await ctx.respond(
                "❌ Bu komutu kullanmak için `Emojileri ve Çıkartmaları Yönet` yetkisine ihtiyacınız var.",
                ephemeral=True
            )
            return

        await ctx.defer()

        try:
            # Parse emoji
            emoji_obj = None
            if emoji.startswith('<:') and emoji.endswith('>'):
                # Custom emoji
                emoji_id = emoji.split(':')[-1][:-1]
                emoji_obj = ctx.guild.get_emoji(int(emoji_id))
            elif emoji.isdigit():
                # Emoji ID
                emoji_obj = ctx.guild.get_emoji(int(emoji))
            else:
                # Try to find by name
                emoji_obj = discord.utils.get(ctx.guild.emojis, name=emoji)

            if not emoji_obj:
                await ctx.followup.send(
                    embed=discord.Embed(
                        title="❌ Emoji Bulunamadı",
                        description="Belirtilen emoji bu sunucuda bulunamadı.",
                        color=discord.Color.red()
                    )
                )
                return

            emoji_name = emoji_obj.name
            emoji_url = emoji_obj.url

            await emoji_obj.delete(reason=f"{ctx.author} tarafından kaldırıldı")

            embed = discord.Embed(
                title="✅ Emoji Başarıyla Kaldırıldı",
                description=f"`{emoji_name}` emojisi sunucudan kaldırıldı!",
                color=discord.Color.red()
            )

            embed.add_field(name="İsim", value=emoji_name, inline=True)
            embed.add_field(name="Kaldıran", value=ctx.author.mention, inline=True)
            embed.set_thumbnail(url=emoji_url)

            await ctx.followup.send(embed=embed)

        except discord.HTTPException as e:
            embed = discord.Embed(
                title="❌ Emoji Kaldırılamadı",
                description=f"Bir hata oluştu:\n```{e}```",
                color=discord.Color.red()
            )
            await ctx.followup.send(embed=embed)

    @discord.slash_command(
        name="rename-emoji",
        description="Sunucudaki bir emojinin adını değiştirir."
    )
    @option("emoji", str, description="Adı değiştirilecek emoji (:emoji_adi: veya emoji ID'si)")
    @option("new_name", str, description="Emojinin yeni adı")
    async def rename_emoji(
        self,
        ctx: discord.ApplicationContext,
        emoji: str,
        new_name: str
    ):
        # Guild check
        if ctx.guild is None:
            await ctx.respond(
                "❌ Bu komut sadece bir sunucu içinde kullanılabilir.",
                ephemeral=True
            )
            return

        # Permission check
        if not ctx.author.guild_permissions.manage_emojis_and_stickers:
            await ctx.respond(
                "❌ Bu komutu kullanmak için `Emojileri ve Çıkartmaları Yönet` yetkisine ihtiyacınız var.",
                ephemeral=True
            )
            return

        # Validate new name
        if not new_name.replace('_', '').replace('-', '').isalnum() or len(new_name) < 2 or len(new_name) > 32:
            await ctx.respond(
                "❌ Emoji adı 2-32 karakter uzunluğunda olmalı ve sadece harf, rakam, alt çizgi ve tire içermelidir.",
                ephemeral=True
            )
            return

        await ctx.defer()

        try:
            # Parse emoji
            emoji_obj = None
            if emoji.startswith('<:') and emoji.endswith('>'):
                # Custom emoji
                emoji_id = emoji.split(':')[-1][:-1]
                emoji_obj = ctx.guild.get_emoji(int(emoji_id))
            elif emoji.isdigit():
                # Emoji ID
                emoji_obj = ctx.guild.get_emoji(int(emoji))
            else:
                # Try to find by name
                emoji_obj = discord.utils.get(ctx.guild.emojis, name=emoji)

            if not emoji_obj:
                await ctx.followup.send(
                    embed=discord.Embed(
                        title="❌ Emoji Bulunamadı",
                        description="Belirtilen emoji bu sunucuda bulunamadı.",
                        color=discord.Color.red()
                    )
                )
                return

            old_name = emoji_obj.name
            emoji_url = emoji_obj.url

            await emoji_obj.edit(name=new_name, reason=f"{ctx.author} tarafından yeniden adlandırıldı")

            embed = discord.Embed(
                title="✅ Emoji Başarıyla Yeniden Adlandırıldı",
                description="Emojinin adı değiştirildi!",
                color=discord.Color.blue()
            )

            embed.add_field(name="Eski Ad", value=old_name, inline=True)
            embed.add_field(name="Yeni Ad", value=new_name, inline=True)
            embed.add_field(name="Değiştiren", value=ctx.author.mention, inline=True)
            embed.set_thumbnail(url=emoji_url)

            await ctx.followup.send(embed=embed)

        except discord.HTTPException as e:
            embed = discord.Embed(
                title="❌ Emoji Adı Değiştirilemedi",
                description=f"Bir hata oluştu:\n```{e}```",
                color=discord.Color.red()
            )
            await ctx.followup.send(embed=embed)


def setup(bot):
    bot.add_cog(EmojiAdd(bot))
