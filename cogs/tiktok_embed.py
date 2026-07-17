# tiktok_embed.py — TikTok → Discord Video Embed Converter
# Uses HLX API (api.hlx.li) to fetch and convert TikTok videos
from __future__ import annotations

import discord
from discord.ext import commands
from discord import option, SlashCommandGroup
import aiohttp
import json
import os
import re
import asyncio
import tempfile
import logging


log = logging.getLogger("bot.tiktok")

# ─────────────────────────────
# Configuration
# ─────────────────────────────
HLX_API_KEY = os.getenv("HLX_API_KEY", "")
HLX_BASE = "https://api.hlx.li"

CONFIG_FILE = "data/tiktok_config.json"

TIKTOK_URL_PATTERN = re.compile(
    r'https?://(?:www\.|vm\.|m\.)?tiktok\.com/\S+'
)

# ─────────────────────────────
# Config helpers
# ─────────────────────────────
def load_config() -> dict:
    if not os.path.exists(CONFIG_FILE):
        return {"auto_channels": []}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"auto_channels": []}


def save_config(data: dict):
    os.makedirs("data", exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# ─────────────────────────────
# Cog
# ─────────────────────────────
class TikTokEmbed(commands.Cog):
    """Convert TikTok videos to Discord-native video embeds"""

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None
        self.config = load_config()

    def _ensure_session(self):
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession()

    async def _hlx_request(self, endpoint: str, params: dict) -> dict | None:
        """Make a request to the HLX API and return JSON response."""
        self._ensure_session()
        url = f"{HLX_BASE}{endpoint}"
        headers = {"X-API-Key": HLX_API_KEY}
        try:
            async with self.session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                if resp.status != 200:
                    log.warning("HLX API error %d for %s", resp.status, endpoint)
                    return None
                return await resp.json()
        except Exception as e:
            log.exception("HLX request failed: %s", e)
            return None

    async def _download_via_hlx(self, tiktok_url: str) -> bytes | None:
        """Download TikTok video via HLX proxy, streaming to disk."""
        self._ensure_session()
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
        tmp.close()

        try:
            async with self.session.get(
                f"{HLX_BASE}/tiktok/video/download",
                params={"url": tiktok_url, "fix_speed": "true"},
                headers={"X-API-Key": HLX_API_KEY},
                timeout=aiohttp.ClientTimeout(total=600),
            ) as resp:
                if resp.status != 200:
                    log.warning("HLX proxy error %d", resp.status)
                    return None

                # Stream to disk in 64KB chunks
                with open(tmp.name, "wb") as f:
                    async for chunk in resp.content.iter_chunked(65536):
                        f.write(chunk)

            file_size = os.path.getsize(tmp.name)
            log.info("HLX proxy downloaded %d bytes (%.1f MB)", file_size, file_size / 1024 / 1024)
            if file_size == 0:
                return None

            with open(tmp.name, "rb") as f:
                return f.read()

        except asyncio.TimeoutError:
            log.warning("HLX proxy timed out (video may be too large)")
            return None
        except Exception as e:
            log.warning("HLX proxy download failed: %s", e)
            return None
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)

    # ─────────────────────────
    # Compression (via pyhandbrake)
    # ─────────────────────────
    async def _compress_video(self, input_path: str, max_size: int = 20 * 1024 * 1024) -> str | None:
        """Compress video with HandBrakeCLI via pyhandbrake if size exceeds max_size.
        Returns path to compressed file (or original if no compression/tool needed)."""
        current_size = os.path.getsize(input_path)
        if current_size <= max_size:
            return input_path  # No compression needed

        # Check if HandBrakeCLI is available (PATH or project folder)
        import shutil
        hb_path = shutil.which("HandBrakeCLI")
        if not hb_path:
            local_hb = os.path.join(os.path.dirname(__file__), "..", "HandBrakeCLI.exe")
            if os.path.exists(local_hb):
                hb_path = os.path.abspath(local_hb)
                # Add to PATH so pyhandbrake can find it
                os.environ["PATH"] = os.path.dirname(hb_path) + os.pathsep + os.environ.get("PATH", "")
        if not hb_path:
            log.warning("HandBrakeCLI not found, skipping compression (%.1f MB file)", current_size / 1024 / 1024)
            return input_path
        else:
            log.info("Using HandBrakeCLI: %s", hb_path)

        out = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4").name
        log.info("Compressing video: %.1f MB -> %s", current_size / 1024 / 1024, out)

        try:
            from handbrake import HandBrake
            from handbrake.models import Progress

            hb = HandBrake()
            # Use a fast preset with good quality/size balance
            preset = hb.get_preset("Fast 1080p30")
            if preset:
                layer = preset.preset_list[0]
                layer["PresetName"] = "zyre_compress"
                # Quality (lower CRF = better quality, higher = smaller)
                layer["VideoQualitySlider"] = 28
                layer["VideoEncoder"] = "x264"
                # 60fps support — keep source framerate, no limit
                layer["VideoFramerate"] = "auto"
                layer["VideoFramerateMode"] = "cfr"
                layer["VideoPeakFramerate"] = 60.0
                # Audio
                layer["AudioEncoder"] = "aac"
                layer["AudioBitrate"] = 64

                loop = asyncio.get_event_loop()
                await loop.run_in_executor(None, lambda: hb.convert_title(
                    input_path, out, "main",
                    preset="zyre_compress",
                    presets=[preset],
                ))
            else:
                # Fallback: use CLI default
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(None, lambda: hb.convert_title(
                    input_path, out, "main",
                ))

            compressed = os.path.getsize(out)
            log.info("Compressed: %.1f MB -> %.1f MB (%.0f%%)",
                     current_size / 1024 / 1024,
                     compressed / 1024 / 1024,
                     compressed / current_size * 100)
            return out
        except Exception as e:
            log.warning("Compression failed: %s, using original", e)
            self._safe_unlink(out)
            return input_path

    @staticmethod
    def _safe_unlink(path: str):
        try:
            if os.path.exists(path):
                os.unlink(path)
        except OSError:
            pass

    # ─────────────────────────
    # Video processing
    # ─────────────────────────
    async def process_tiktok_url(self, tiktok_url: str) -> dict | None:
        """Fetch TikTok video info + download via HLX proxy + compress.

        Returns dict with keys: video_bytes, title, author, avatar, likes, plays
        or None on failure.
        """
        # Step 1 — Get video metadata
        info = await self._hlx_request("/tiktok/video", {"url": tiktok_url})
        if not info:
            return None

        data = info
        author_info = data.get("author", {}) or {}

        # Step 2 — Download video via HLX proxy
        video_bytes = await self._download_via_hlx(tiktok_url)
        if not video_bytes:
            return None

        # Step 3 — Write to temp file for optional compression
        tmp_raw = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
        compressed_path = tmp_raw.name
        try:
            tmp_raw.write(video_bytes)
            tmp_raw.close()

            # Compress if needed (and if ffmpeg is available)
            compressed_path = await self._compress_video(tmp_raw.name)

            # Read final bytes
            with open(compressed_path, "rb") as f:
                final_bytes = f.read()

            log.info("Final video size: %.1f MB", len(final_bytes) / 1024 / 1024)
        finally:
            self._safe_unlink(tmp_raw.name)
            # If compression created a separate file, clean it too
            if compressed_path != tmp_raw.name:
                self._safe_unlink(compressed_path)

        return {
            "video_bytes": final_bytes,
            "title": data.get("title") or data.get("description", "TikTok Video"),
            "author_name": author_info.get("nickname") or author_info.get("username", "Unknown"),
            "author_avatar": author_info.get("avatarMedium") or author_info.get("avatar"),
            "likes": data.get("digg_count") or data.get("like_count", 0),
            "plays": data.get("play_count") or data.get("view_count", 0),
            "comments": data.get("comment_count", 0),
            "shares": data.get("share_count", 0),
        }

    async def send_video_embed(
        self,
        channel: discord.TextChannel,
        result: dict,
        author: discord.User | None = None,
    ):
        """Send the converted TikTok video as a Discord embed + attachment.
        Uses a temp file which is deleted immediately after sending."""
        video_bytes = result["video_bytes"]

        # Write to a temporary file, send, then delete
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
        try:
            tmp.write(video_bytes)
            tmp.close()

            file = discord.File(tmp.name, filename="tiktok_video.mp4")

            embed = discord.Embed(
                title=result["title"][:256],
                color=discord.Color(0xFE2C55),  # TikTok red/pink
            )
            embed.set_author(
                name=f"@{result['author_name']}",
                icon_url=result.get("author_avatar"),
            )

            stats_parts = []
            if result.get("plays"):
                stats_parts.append(f"👁 {self._format_num(result['plays'])}")
            if result.get("likes"):
                stats_parts.append(f"❤ {self._format_num(result['likes'])}")
            if result.get("comments"):
                stats_parts.append(f"💬 {self._format_num(result['comments'])}")
            if result.get("shares"):
                stats_parts.append(f"↗ {self._format_num(result['shares'])}")
            if stats_parts:
                embed.add_field(name="İstatistikler", value=" • ".join(stats_parts), inline=False)

            if author:
                embed.set_footer(text=f"Dönüştüren: {author.display_name}", icon_url=author.display_avatar.url)
            else:
                embed.set_footer(text="Prompt Kıraathanesi Botu ile dönüştürüldü")

            await channel.send(embed=embed, file=file)
        finally:
            # Ensure temp file is deleted from disk
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)

    @staticmethod
    def _format_num(n: int | float) -> str:
        if n >= 1_000_000:
            return f"{n / 1_000_000:.1f}M"
        elif n >= 1_000:
            return f"{n / 1_000:.1f}K"
        return str(n)

    # ─────────────────────────
    # Listener: Auto-convert in configured channels
    # ─────────────────────────
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # Ignore bots
        if message.author.bot:
            return
        if not message.guild:
            return

        # Check if this channel is in the auto-convert list
        self.config = load_config()
        if message.channel.id not in self.config.get("auto_channels", []):
            return

        # Find TikTok URL in the message
        match = TIKTOK_URL_PATTERN.search(message.content)
        if not match:
            return

        tiktok_url = match.group(0).rstrip(".,!?;:)")
        log.info("Auto-converting TikTok URL from %s: %s", message.author, tiktok_url)

        # Let user know we're processing
        processing_msg = await message.channel.send(
            f"⏳ TikTok videosu dönüştürülüyor... {message.author.mention}"
        )

        try:
            result = await self.process_tiktok_url(tiktok_url)
            if result:
                await processing_msg.delete()
                await self.send_video_embed(message.channel, result, message.author)
                # Delete the original TikTok link message after successful conversion
                try:
                    await message.delete()
                except discord.Forbidden:
                    pass
            else:
                await processing_msg.edit(
                    content=f"❌ TikTok videosu dönüştürülemedi. {message.author.mention}"
                )
        except Exception as e:
            log.exception("Auto-convert error")
            await processing_msg.edit(
                content=f"⚠️ Bir hata oluştu: {e} {message.author.mention}"
            )

    # ─────────────────────────
    # Slash command: Manual convert
    # ─────────────────────────
    @commands.slash_command(
        name="tiktok",
        description="Bir TikTok video bağlantısını Discord video gömüsüne dönüştürür"
    )
    @option("url", str, description="TikTok video URL'si (örn: https://www.tiktok.com/@kullanici/video/123...)")
    async def tiktok_embed(self, ctx: discord.ApplicationContext, url: str):
        """Convert a TikTok URL into a playable Discord video embed."""
        await ctx.defer()

        # Validate URL
        if not TIKTOK_URL_PATTERN.match(url.strip()):
            await ctx.respond("❌ Geçersiz TikTok URL'si. Lütfen geçerli bir TikTok video bağlantısı girin.", ephemeral=True)
            return

        tiktok_url = url.strip().rstrip(".,!?;:)")
        log.info("Manual convert by %s: %s", ctx.author, tiktok_url)

        result = await self.process_tiktok_url(tiktok_url)
        if not result:
            await ctx.respond(
                "❌ TikTok videosu alınamadı. Video gizli, silinmiş veya API kullanılamıyor olabilir.",
                ephemeral=True
            )
            return

        await self.send_video_embed(ctx.channel, result, ctx.author)
        await ctx.respond("✅ Video başarıyla dönüştürüldü!", ephemeral=True)

    # ─────────────────────────
    # Slash command: Configure auto channels
    # ─────────────────────────
    tiktok_channel = SlashCommandGroup("tiktok-channel", "TikTok otomatik dönüştürme kanallarını yönet")

    @tiktok_channel.command(
        name="add",
        description="Otomatik TikTok gömü dönüşümü için bir kanal ekle"
    )
    @commands.has_permissions(manage_guild=True)
    @option("channel", discord.TextChannel, description="İzlenecek kanal", required=False)
    async def channel_add(self, ctx: discord.ApplicationContext, channel: discord.TextChannel = None):
        """Add a channel where TikTok links are auto-converted to video embeds."""
        target = channel or ctx.channel
        self.config = load_config()
        channels = self.config.setdefault("auto_channels", [])

        if target.id in channels:
            await ctx.respond(f"⚠️ {target.mention} zaten otomatik dönüştürme listesinde.", ephemeral=True)
            return

        channels.append(target.id)
        save_config(self.config)
        await ctx.respond(
            f"✅ {target.mention} otomatik dönüştürme listesine eklendi.\n"
            f"Burada paylaşılan TikTok linkleri otomatik olarak video gömüsüne dönüştürülecek.",
            ephemeral=True
        )

    @tiktok_channel.command(
        name="remove",
        description="Otomatik dönüştürme listesinden bir kanalı çıkar"
    )
    @commands.has_permissions(manage_guild=True)
    @option("channel", discord.TextChannel, description="Çıkarılacak kanal", required=False)
    async def channel_remove(self, ctx: discord.ApplicationContext, channel: discord.TextChannel = None):
        """Remove a channel from the auto-convert list."""
        target = channel or ctx.channel
        self.config = load_config()
        channels = self.config.get("auto_channels", [])

        if target.id not in channels:
            await ctx.respond(f"⚠️ {target.mention} otomatik dönüştürme listesinde değil.", ephemeral=True)
            return

        channels.remove(target.id)
        save_config(self.config)
        await ctx.respond(
            f"✅ {target.mention} otomatik dönüştürme listesinden çıkarıldı.",
            ephemeral=True
        )

    @tiktok_channel.command(
        name="list",
        description="Otomatik dönüştürme için yapılandırılmış tüm kanalları listele"
    )
    @commands.has_permissions(manage_guild=True)
    async def channel_list(self, ctx: discord.ApplicationContext):
        """Show all channels that auto-convert TikTok links."""
        self.config = load_config()
        channels = self.config.get("auto_channels", [])

        if not channels:
            await ctx.respond(
                "📭 Otomatik dönüştürme için yapılandırılmış kanal yok.\n"
                "Eklemek için `/tiktok-channel add` komutunu kullanın.",
                ephemeral=True
            )
            return

        lines = []
        for cid in channels:
            ch = ctx.guild.get_channel(cid)
            lines.append(f"• {ch.mention if ch else f'`{cid}` (silinmiş)'}")

        embed = discord.Embed(
            title="📺 TikTok Otomatik Dönüştürme Kanalları",
            description="\n".join(lines),
            color=discord.Color(0xFE2C55)
        )
        embed.set_footer(text=f"Toplam: {len(channels)} kanal")
        await ctx.respond(embed=embed, ephemeral=True)

    # ─────────────────────────
    # Cleanup
    # ─────────────────────────
    def cog_unload(self):
        if self.session and not self.session.closed:
            asyncio.create_task(self.session.close())


def setup(bot: discord.Bot):
    bot.add_cog(TikTokEmbed(bot))
