# cogs/hello.py — example Cog and slash command
import discord
from discord.ext import commands

class Hello(commands.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @discord.slash_command(name="hello", description="Selam ver!")
    async def hello(self, ctx: discord.ApplicationContext):
        await ctx.respond(f"Selam, {ctx.author.mention}! 👋")

def setup(bot: discord.Bot):
    bot.add_cog(Hello(bot))
