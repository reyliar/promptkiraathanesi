# bot.py — Pycord GLOBAL commands + Server Lock (Crash-safe)

import os
import sys
import logging

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from pathlib import Path

import discord
from discord.ext import commands
from discord import ApplicationContext
from dotenv import load_dotenv

# ----------------------------
# Bootstrap
# ----------------------------
if not any(key.startswith("RAILWAY_") for key in os.environ):
    load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
ALLOWED_GUILD_ID = int(os.getenv("SERVER_ID", "0"))
LOG_CHANNEL = int(os.getenv("MODLOG_CHANNEL", "0"))
# Role ID to assign to bots
BOT_ROLE_ID = int(os.getenv("BOT_ROLE_ID", "0"))

if not TOKEN:
    print("[ERROR] DISCORD_TOKEN missing in .env")
    sys.exit(1)

if not ALLOWED_GUILD_ID:
    print("[ERROR] SERVER_ID missing in .env")
    sys.exit(1)

# ----------------------------
# Logging
# ----------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s: %(message)s",
)
log = logging.getLogger("bot")

# ----------------------------
# INTENTS
# ----------------------------
intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True

# ----------------------------
# BOT
# ----------------------------
bot = discord.Bot(intents=intents)
bot.owner_id = int(os.getenv("OWNER_ID", "0"))


# ----------------------------
# SAFE RESPOND HELPER
# ----------------------------
async def safe_respond(ctx: ApplicationContext, *args, **kwargs):
    try:
        if ctx.response.is_done():
            await ctx.followup.send(*args, **kwargs)
        else:
            await ctx.respond(*args, **kwargs)
    except Exception as e:
        log.warning("Respond failed: %s", e)


# ----------------------------
# GLOBAL SERVER CHECK
# ----------------------------
@bot.check
async def global_server_check(ctx: ApplicationContext):

    if ctx.guild is None:
        await safe_respond(
            ctx,
            "❌ Komutlar DM'de kullanılamaz.",
            ephemeral=True
        )
        return False

    if ctx.guild.id != ALLOWED_GUILD_ID:
        await safe_respond(
            ctx,
            "❌ Bu komut bu sunucuda kullanılamaz.",
            ephemeral=True
        )
        return False

    return True


# ----------------------------
# READY
# ----------------------------
@bot.event
async def on_ready():

    log.info("Logged in as %s (%s)", bot.user, bot.user.id)

    await bot.change_presence(
        status=discord.Status.do_not_disturb,
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="☕ Prompt Kıraathanesi"
        ),
    )

    # Log channel message
    try:
        ch = bot.get_channel(LOG_CHANNEL)
        if ch:
            await ch.send("✅ Bot yeniden başlatma tamamlandı.")
    except Exception as e:
        log.warning("Log channel send failed: %s", e)

    log.info("Yüklenen komut sayısı: %d", len(bot.application_commands))

@bot.event
async def on_member_join(member: discord.Member):

    # If the joining member is a bot
    if member.bot:
        role = member.guild.get_role(BOT_ROLE_ID)

        if role:
            try:
                await member.add_roles(role)
                print(f"Bot'a rol atandı: {member}.")
            except discord.Forbidden:
                print("Rol atanamadı. Bot rolü yeterince yukarıda mı?")




# ----------------------------
# ERROR HANDLER
# ----------------------------
@bot.event
async def on_application_command_error(ctx: ApplicationContext, error: Exception):

    if isinstance(error, commands.CheckFailure):
        return

    if isinstance(error, commands.MissingPermissions):
        await safe_respond(
            ctx,
            "❌ Bu komut için yetkiniz yok.",
            ephemeral=True
        )
        return

    log.exception("Command error: %s", error)

    await safe_respond(
        ctx,
        "⚠️ Beklenmeyen bir hata oluştu.",
        ephemeral=True
    )


# ----------------------------
# EXTENSION LOADER
# ----------------------------
def load_extensions_from(folder="cogs"):

    base = Path(folder)

    if not base.exists():
        log.warning("No cogs folder found.")
        return

    for file in base.glob("*.py"):
        if file.name.startswith("_"):
            continue

        module = f"{folder}.{file.stem}"

        try:
            bot.load_extension(module)
            log.info("Loaded: %s", module)
        except Exception as e:
            log.exception("Failed loading %s -> %s", module, e)


# ----------------------------
# START
# ----------------------------
if __name__ == "__main__":
    try:
        load_extensions_from("cogs")
        bot.run(TOKEN)
    except Exception as e:
        log.exception("BOT CRASHED: %s", e)
