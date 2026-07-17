# member_counter.py — Member Count Voice Channel

import discord
from discord.ext import commands
from discord import ApplicationContext
import json
import os


class MemberCounter(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.member_count_channel_id = None
        self.config_file = "data/member_counter_config.json"
        self.load_config()

    def load_config(self):
        """Load the saved channel ID from a JSON file"""
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r") as f:
                    data = json.load(f)
                    self.member_count_channel_id = data.get("channel_id")
            except:
                pass

    def save_config(self):
        """Save the channel ID to a JSON file"""
        os.makedirs("data", exist_ok=True)
        with open(self.config_file, "w") as f:
            json.dump({"channel_id": self.member_count_channel_id}, f)

    @commands.Cog.listener()
    async def on_ready(self):
        """Confirm bot is ready and check if the channel still exists"""
        if self.member_count_channel_id:
            # Search for the channel in all guilds
            for guild in self.bot.guilds:
                channel = guild.get_channel(self.member_count_channel_id)
                if channel:
                    # If the channel still exists, update the count
                    new_count = guild.member_count
                    new_name = f"⟫ #{new_count}"
                    try:
                        if channel.name != new_name:
                            await channel.edit(name=new_name)
                    except:
                        pass
                    return
            
            # If the channel was deleted, clear the ID
            self.member_count_channel_id = None
            self.save_config()

    @discord.slash_command(
        name="mcounter_create",
        description="Üye sayısını gösteren bir ses kanalı oluşturur"
    )
    async def create_member_counter(self, ctx: ApplicationContext):
        """Create a voice channel that shows the member count"""
        
        await ctx.defer()
        
        try:
            guild = ctx.guild
            member_count = guild.member_count

            # Create voice channel
            channel_name = f"⟫ #{member_count}"
            
            voice_channel = await guild.create_voice_channel(
                name=channel_name,
                category=None
            )

            # Set permissions so no one can connect
            await voice_channel.set_permissions(
                guild.default_role,
                connect=False,
                view_channel=True
            )

            # Ensure the bot has permissions
            await voice_channel.set_permissions(
                self.bot.user,
                connect=True,
                move_members=True,
                manage_channels=True,
                manage_roles=True
            )

            # Save the channel ID
            self.member_count_channel_id = voice_channel.id
            self.save_config()

            await ctx.respond(
                f"✅ Üye sayacı kanalı oluşturuldu: {voice_channel.mention}",
                ephemeral=True
            )

        except Exception as e:
            await ctx.respond(
                f"❌ Hata: {str(e)}",
                ephemeral=True
            )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        """Member joins the server, update the count"""
        if self.member_count_channel_id is None:
            return

        try:
            guild = member.guild
            channel = guild.get_channel(self.member_count_channel_id)

            if channel:
                new_count = guild.member_count
                new_name = f"⟫ #{new_count}"
                await channel.edit(name=new_name)
        except Exception as e:
            print(f"Member join update error: {e}")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        """Member leaves the server, update the count"""
        if self.member_count_channel_id is None:
            return

        try:
            guild = member.guild
            channel = guild.get_channel(self.member_count_channel_id)

            if channel:
                new_count = guild.member_count
                new_name = f"⟫ #{new_count}"
                await channel.edit(name=new_name)
        except Exception as e:
            print(f"Member remove update error: {e}")

    @discord.slash_command(
        name="mcounter_delete",
        description="Üye sayacı ses kanalını siler"
    )
    async def delete_member_counter(self, ctx: ApplicationContext):
        """Delete the member counter voice channel"""
        
        await ctx.defer()
        
        if self.member_count_channel_id is None:
            await ctx.respond(
                "❌ Aktif üye sayacı kanalı bulunamadı.",
                ephemeral=True
            )
            return

        try:
            guild = ctx.guild
            channel = guild.get_channel(self.member_count_channel_id)

            if channel:
                channel_name = channel.name
                await channel.delete()
                self.member_count_channel_id = None
                self.save_config()
                await ctx.respond(
                    f"✅ Kanal silindi: {channel_name}",
                    ephemeral=True
                )
            else:
                await ctx.respond(
                    "❌ Kanal bulunamadı.",
                    ephemeral=True
                )
        except Exception as e:
            await ctx.respond(
                f"❌ Hata: {str(e)}",
                ephemeral=True
            )


def setup(bot):
    bot.add_cog(MemberCounter(bot))
