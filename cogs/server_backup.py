# cogs/server_backup.py — Server backup & restore system
from __future__ import annotations
import discord
from discord.ext import commands
from discord.commands import SlashCommandGroup, Option
import json
import os
import datetime
import asyncio
import logging

log = logging.getLogger("bot.backup")

BACKUP_DIR = "server_backups"

# ==========================================
# HELPER FUNCTIONS
# ==========================================

def _ensure_backup_dir():
    """Ensure the backup directory exists."""
    os.makedirs(BACKUP_DIR, exist_ok=True)


def _timestamp():
    return datetime.datetime.utcnow().isoformat() + "Z"


def _permissions_to_dict(permissions: discord.Permissions) -> dict:
    """Convert discord.Permissions object to dict."""
    return {
        "value": permissions.value,
        "allowed": [k for k, v in permissions if v]
    }


def _overwrite_to_dict(overwrite: discord.PermissionOverwrite) -> dict:
    """Convert discord.PermissionOverwrite to dict."""
    data = {}
    for perm_name in discord.Permissions.VALID_FLAGS:
        val = getattr(overwrite, perm_name, None)
        if val is not None:
            data[perm_name] = val
    return data


def _dict_to_permission_overwrite(data: dict) -> discord.PermissionOverwrite:
    """Convert dict to discord.PermissionOverwrite."""
    kwargs = {k: v for k, v in data.items() if k in discord.Permissions.VALID_FLAGS}
    return discord.PermissionOverwrite(**kwargs)


def _serialize_overwrites(channel) -> list:
    """Serialize permission overwrites from a channel."""
    entries = []
    for target, overwrite in channel.overwrites.items():
        entry = {
            "type": "role" if isinstance(target, discord.Role) else "member",
            "name": target.name if isinstance(target, discord.Role) else str(target),
            "id": target.id,
            "allow": overwrite.pair()[0].value,
            "deny": overwrite.pair()[1].value,
            "overwrites": _overwrite_to_dict(overwrite),
        }
        entries.append(entry)
    return entries


# ==========================================
# COG
# ==========================================

class ServerBackup(commands.Cog):
    """Server backup and restore system"""

    server = SlashCommandGroup("server", "Sunucu yedekleme ve yönetim komutları")

    def __init__(self, bot: discord.Bot):
        self.bot = bot
        _ensure_backup_dir()

    # ------------------------------------------
    # BACKUP (YEDEKLEME)
    # ------------------------------------------

    @server.command(name="backup", description="🔄 Bu sunucunun tam yedeğini al (roller, kanallar, izinler)")
    @commands.is_owner()
    async def cmd_backup(
        self,
        ctx: discord.ApplicationContext,
        name: Option(str, "Yedek için bir isim verin", required=True),
    ):
        await ctx.defer(ephemeral=True)

        guild = ctx.guild
        if not guild:
            await ctx.respond("❌ Bu komut sadece bir sunucu içinde kullanılabilir.", ephemeral=True)
            return

        try:
            backup_data = await self._collect_backup(guild, name)
            filename = self._save_backup(backup_data)

            embed = discord.Embed(
                title="✅ Yedek Oluşturuldu",
                color=discord.Color.green(),
                timestamp=datetime.datetime.utcnow(),
            )
            embed.add_field(name="📛 Yedek Adı", value=f"`{name}`", inline=True)
            embed.add_field(name="🆔 Yedek ID", value=f"`{backup_data['backup_id']}`", inline=True)
            embed.add_field(name="📁 Dosya", value=f"`{filename}`", inline=False)
            embed.add_field(name="👥 Roller", value=str(len(backup_data["roles"])), inline=True)
            embed.add_field(name="📂 Kategoriler", value=str(len(backup_data["categories"])), inline=True)
            embed.add_field(name="💬 Kanallar", value=str(len(backup_data["channels"])), inline=True)
            embed.set_footer(text=f"Sunucu: {guild.name}")

            await ctx.respond(embed=embed, ephemeral=True)

        except Exception as e:
            log.exception("Yedekleme başarısız")
            await ctx.respond(f"❌ Yedekleme başarısız: `{e}`", ephemeral=True)

    async def _collect_backup(self, guild: discord.Guild, name: str) -> dict:
        """Collect all roles, categories, and channels from the server."""
        backup_id = datetime.datetime.utcnow().strftime("%Y%m%d_%H%M%S")

        # --- Roles (including @everyone, sorted by position) ---
        roles_data = []
        # Sort roles from highest to lowest (position descending)
        sorted_roles = sorted(guild.roles, key=lambda r: r.position, reverse=True)
        for role in sorted_roles:
            role_entry = {
                "name": role.name,
                "color": role.color.value,
                "hoist": role.hoist,
                "mentionable": role.mentionable,
                "permissions": role.permissions.value,
                "position": role.position,
                "display_icon": None,
                "unicode_emoji": role.unicode_emoji,
                "is_default": role.is_default(),
                "is_bot_managed": role.is_bot_managed(),
                "is_integration": role.is_integration(),
                "is_premium_subscriber": role.is_premium_subscriber(),
            }
            # Role icon (if any) - only for boost level 2+ servers
            if role.icon:
                role_entry["display_icon"] = role.icon.url if isinstance(role.icon, discord.Asset) else str(role.icon)
            roles_data.append(role_entry)

        # Reverse roles back to original order (lowest to highest - for creation order)
        roles_data.reverse()

        # --- Categories ---
        categories_data = []
        sorted_categories = sorted(guild.categories, key=lambda c: c.position)
        for cat in sorted_categories:
            cat_entry = {
                "name": cat.name,
                "position": cat.position,
                "permission_overwrites": _serialize_overwrites(cat),
            }
            categories_data.append(cat_entry)

        # --- Channels ---
        channels_data = []
        # All channels (voice, text, news, stage, forum, etc.)
        all_channels = sorted(guild.channels, key=lambda c: (c.type, c.position))

        for channel in all_channels:
            # Skip categories since they are already collected separately
            if isinstance(channel, discord.CategoryChannel):
                continue

            ch_entry = {
                "name": channel.name,
                "type": channel.type.value,
                "position": channel.position,
                "topic": getattr(channel, "topic", None),
                "nsfw": getattr(channel, "nsfw", False),
                "slowmode_delay": getattr(channel, "slowmode_delay", 0),
                "bitrate": getattr(channel, "bitrate", None),
                "user_limit": getattr(channel, "user_limit", 0),
                "category_name": channel.category.name if channel.category else None,
                "permission_overwrites": _serialize_overwrites(channel),
            }
            channels_data.append(ch_entry)

        backup_data = {
            "backup_id": backup_id,
            "backup_name": name,
            "created_at": _timestamp(),
            "guild_name": guild.name,
            "guild_id": guild.id,
            "guild_description": guild.description,
            "icon_url": str(guild.icon.url) if guild.icon else None,
            "banner_url": str(guild.banner.url) if guild.banner else None,
            "roles": roles_data,
            "categories": categories_data,
            "channels": channels_data,
        }
        return backup_data

    def _save_backup(self, data: dict) -> str:
        """Save backup data to a JSON file."""
        _ensure_backup_dir()
        filename = f"backup_{data['backup_id']}_{data['guild_id']}.json"
        filepath = os.path.join(BACKUP_DIR, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

        return filename

    # ------------------------------------------
    # BACKUP LİSTELEME
    # ------------------------------------------

    @server.command(name="backups", description="📋 Mevcut yedekleri listele")
    @commands.is_owner()
    async def cmd_backups(self, ctx: discord.ApplicationContext):
        await ctx.defer(ephemeral=True)

        backups = self._list_backups()
        if not backups:
            await ctx.respond("📭 Henüz hiç yedek bulunamadı.", ephemeral=True)
            return

        embed = discord.Embed(
            title="📋 Mevcut Yedekler",
            color=discord.Color.blue(),
        )

        for b in backups[:10]:  # Show up to 10 backups
            created = b.get("created_at", "?")
            embed.add_field(
                name=f"📌 {b.get('backup_name', 'İsimsiz')}",
                value=(
                    f"🆔 `{b.get('backup_id', '?')}`\n"
                    f"🌐 `{b.get('guild_name', '?')}`\n"
                    f"📅 `{created}`\n"
                    f"👥 {b.get('role_count', 0)} rol | "
                    f"📂 {b.get('category_count', 0)} kategori | "
                    f"💬 {b.get('channel_count', 0)} kanal"
                ),
                inline=False,
            )

        embed.set_footer(text=f"Toplam {len(backups)} yedek • Detaylar için /server backupinfo <id>")
        await ctx.respond(embed=embed, ephemeral=True)

    # ------------------------------------------
    # BACKUP INFO
    # ------------------------------------------

    @server.command(name="backupinfo", description="📄 Bir yedek hakkında detaylı bilgi göster")
    @commands.is_owner()
    async def cmd_backupinfo(
        self,
        ctx: discord.ApplicationContext,
        backup_id: Option(str, "Yedek ID", required=True),
    ):
        await ctx.defer(ephemeral=True)

        backup = self._load_backup(backup_id)
        if not backup:
            await ctx.respond(f"❌ `{backup_id}` ID'li yedek bulunamadı.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"📄 Yedek: {backup.get('backup_name', 'İsimsiz')}",
            color=discord.Color.blue(),
            description=(
                f"**🆔 Yedek ID:** `{backup['backup_id']}`\n"
                f"**🌐 Sunucu:** `{backup.get('guild_name', '?')}` (ID: `{backup.get('guild_id', '?')}`)\n"
                f"**📅 Oluşturulma:** `{backup.get('created_at', '?')}`\n"
            ),
        )
        roles = backup.get("roles", [])
        categories = backup.get("categories", [])
        channels = backup.get("channels", [])

        embed.add_field(name="👥 Roller", value=f"**{len(roles)}** rol", inline=True)
        embed.add_field(name="📂 Kategoriler", value=f"**{len(categories)}** kategori", inline=True)
        embed.add_field(name="💬 Kanallar", value=f"**{len(channels)}** kanal", inline=True)

        # List first 15 roles
        if roles:
            role_list = "\n".join(
                f"• `{r['name']}` (🟦 #{r['color']:06x})" if r['color'] else f"• `{r['name']}`"
                for r in roles[:15]
            )
            embed.add_field(name="📋 Roller (ilk 15)", value=f"```{role_list[:1000]}```", inline=False)

        await ctx.respond(embed=embed, ephemeral=True)

    # ------------------------------------------
    # BACKUP DELETE
    # ------------------------------------------

    @server.command(name="backupdelete", description="🗑️ Bir yedeği sil")
    @commands.is_owner()
    async def cmd_backupdelete(
        self,
        ctx: discord.ApplicationContext,
        backup_id: Option(str, "Silinecek yedek ID'si", required=True),
    ):
        await ctx.defer(ephemeral=True)

        deleted = self._delete_backup(backup_id)
        if deleted:
            await ctx.respond(f"🗑️ `{backup_id}` yedeği silindi.", ephemeral=True)
        else:
            await ctx.respond(f"❌ `{backup_id}` ID'li yedek bulunamadı.", ephemeral=True)

    # ------------------------------------------
    # RESTORE
    # ------------------------------------------

    @server.command(name="restore", description="♻️ Bir yedeği başka bir sunucuya geri yükle")
    @commands.is_owner()
    async def cmd_restore(
        self,
        ctx: discord.ApplicationContext,
        target_server_id: Option(str, "Hedef sunucu ID'si", required=True),
        backup_id: Option(str, "Geri yüklenecek yedek ID'si", required=True),
    ):
        await ctx.defer(ephemeral=False)  # Make it visible to everyone

        # Load the backup
        backup = self._load_backup(backup_id)
        if not backup:
            await ctx.respond(f"❌ `{backup_id}` ID'li yedek bulunamadı.", ephemeral=True)
            return

        # Find the target server
        try:
            target_id = int(target_server_id)
        except ValueError:
            await ctx.respond("❌ Geçersiz sunucu ID'si. Lütfen sayısal bir ID girin.", ephemeral=True)
            return

        target_guild = self.bot.get_guild(target_id)
        if not target_guild:
            await ctx.respond(
                f"❌ Hedef sunucu bulunamadı. Botun `{target_id}` ID'li sunucuda olduğundan emin olun.",
                ephemeral=True,
            )
            return

        # Confirmation message
        confirm_view = ConfirmRestoreView(self, backup, target_guild, ctx.author)
        embed = discord.Embed(
            title="⚠️ Geri Yükleme Onayı",
            color=discord.Color.gold(),
            description=(
                f"**Yedek:** `{backup['backup_name']}` (`{backup['backup_id']}`)\n"
                f"**Kaynak Sunucu:** `{backup.get('guild_name', '?')}`\n"
                f"**Hedef Sunucu:** `{target_guild.name}` (ID: `{target_guild.id}`)\n\n"
                f"**⚙️ Sırasıyla yapılacak işlemler:**\n"
                f"① 🗑️ Hedef sunucudaki **TÜM kanallar** silinecek\n"
                f"② 🗑️ **TÜM silinebilir roller** silinecek\n"
                f"③ 🌐 **Topluluk modu** etkinleştirilecek\n"
                f"④ 👥 {len(backup.get('roles', []))} **rol** oluşturulacak\n"
                f"⑤ 📂 {len(backup.get('categories', []))} **kategori** oluşturulacak\n"
                f"⑥ 💬 {len(backup.get('channels', []))} **kanal** oluşturulacak\n\n"
                f"⏱️ Bu işlem birkaç dakika sürebilir.\n"
                f"**⚠️ UYARI:** Bu işlem **GERİ ALINAMAZ!** "
                f"Hedef sunucudaki tüm kanallar, roller ve yapılandırmalar silinecek."
            ),
        )
        embed.set_footer(text="Onaylamak için aşağıdaki kırmızı butonu kullanın • 60 saniye içinde otomatik iptal")
        await ctx.respond(embed=embed, view=confirm_view, ephemeral=False)

    async def _execute_restore(self, interaction: discord.Interaction, backup: dict, target_guild: discord.Guild):
        """Execute the actual restore process."""
        status_msg = await interaction.followup.send(f"⏳ **{target_guild.name}** sunucusuna geri yükleme başlatılıyor...")

        try:
            # 0. Clean up the target server (delete all existing channels and roles)
            await status_msg.edit(content="⏳ **Adım 0/6:** Hedef sunucu temizleniyor (kanallar & roller)...")
            await self._cleanup_target_guild(target_guild)

            # 1. Enable community mode
            await status_msg.edit(content="⏳ **Adım 1/6:** Topluluk modu etkinleştiriliyor...")
            await self._enable_community_mode(target_guild)

            # 2. Create roles
            await status_msg.edit(content="⏳ **Adım 2/6:** Roller oluşturuluyor...")
            role_map = await self._restore_roles(target_guild, backup.get("roles", []))

            # 3. Set @everyone permissions
            await status_msg.edit(content="⏳ **Adım 3/6:** @everyone izinleri ayarlanıyor...")
            await self._restore_everyone_permissions(target_guild, backup.get("roles", []))

            # 4. Create categories
            await status_msg.edit(content="⏳ **Adım 4/6:** Kategoriler oluşturuluyor...")
            category_map = await self._restore_categories(target_guild, backup.get("categories", []), role_map)

            # 5. Create channels (with permissions)
            await status_msg.edit(content="⏳ **Adım 5/6:** Kanallar oluşturuluyor...")
            await self._restore_channels(target_guild, backup.get("channels", []), role_map, category_map)

            # 6. Fix role positions
            await status_msg.edit(content="⏳ **Adım 6/6:** Rol sıralaması ayarlanıyor...")
            await self._fix_role_positions(target_guild, role_map, backup.get("roles", []))

            await status_msg.edit(
                content=f"✅ **Geri yükleme tamamlandı!** `{backup['backup_name']}` yedeği "
                        f"başarıyla `{target_guild.name}` sunucusuna yüklendi."
            )

        except discord.Forbidden as e:
            log.exception("Geri yükleme izin hatası")
            await status_msg.edit(
                content=f"❌ **İzin Hatası:** Botun yeterli izinleri yok.\nDetay: `{e}`\n\n"
                        f"💡 Bot rolünün en üstte olduğundan ve `Yönetici` veya "
                        f"`Kanalları Yönet` / `Rolleri Yönet` izinlerine sahip olduğundan emin olun."
            )
        except Exception as e:
            log.exception("Geri yükleme başarısız")
            await status_msg.edit(
                content=f"❌ **Geri yükleme başarısız:** `{e}`"
            )

    async def _enable_community_mode(self, guild: discord.Guild):
        """Enable Community mode on the target server."""
        # Create temporary channels for community mode activation
        temp_rules = None
        temp_updates = None
        try:
            temp_rules = await guild.create_text_channel(
                "rules", reason="Community mode activation (temp)"
            )
            temp_updates = await guild.create_text_channel(
                "community-updates", reason="Community mode activation (temp)"
            )

            await guild.edit(
                description=guild.description or "Prompt Kıraathanesi tarafından yönetilen sunucu",
                preferred_locale="en-US",
                rules_channel=temp_rules,
                public_updates_channel=temp_updates,
                verification_level=discord.VerificationLevel.low,
                reason="Sunucu yedek geri yükleme - topluluk modu etkinleştiriliyor",
            )
            await asyncio.sleep(1)

            log.info("Community mode enabled on %s", guild.name)
        except Exception as e:
            log.warning("Topluluk modu etkinleştirilemedi: %s", e)
            raise
        finally:
            # Clean up temp channels (backup channels will be created during restore)
            for ch in [temp_rules, temp_updates]:
                if ch:
                    try:
                        await ch.delete(reason="Geçici topluluk kanalları temizleniyor")
                        await asyncio.sleep(0.3)
                    except Exception:
                        pass

    async def _cleanup_target_guild(self, guild: discord.Guild):
        """Delete all channels and bot-deletable roles from the target server."""
        # --- DELETE CHANNELS ---
        for channel in guild.channels:
            try:
                await channel.delete(reason="Sunucu yedek geri yükleme - temizlik")
                await asyncio.sleep(0.3)
            except discord.Forbidden:
                log.warning("Kanal silinemedi: %s (yetki yok)", channel.name)
                continue
            except Exception as e:
                log.warning("Kanal silinemedi %s: %s", channel.name, e)
                continue

        # --- DELETE ROLES (except @everyone and bot-managed) ---
        # Sort roles from highest to lowest so the bot cannot delete roles above itself
        bot_top_role = guild.me.top_role
        for role in reversed(guild.roles):  # Start from the highest
            if role.is_default():
                continue
            if role.is_bot_managed() or role.is_integration():
                continue
            if role == bot_top_role or role >= bot_top_role:
                continue  # Bot cannot delete its own role or higher
            try:
                await role.delete(reason="Sunucu yedek geri yükleme - temizlik")
                await asyncio.sleep(0.3)
            except discord.Forbidden:
                log.warning("Rol silinemedi: %s (yetki yok)", role.name)
                continue
            except Exception as e:
                log.warning("Rol silinemedi %s: %s", role.name, e)
                continue

    async def _restore_roles(self, guild: discord.Guild, roles_data: list) -> dict:
        """Create roles and return an old-name -> new-role-ID map."""
        role_map = {}  # "role_name" -> discord.Role

        # Add @everyone role to the map (already exists)
        role_map["@everyone"] = guild.default_role

        for role_entry in roles_data:
            name = role_entry["name"]

            # Skip @everyone (already exists)
            if role_entry.get("is_default") or name == "@everyone":
                continue

            # Skip bot-managed and integration roles (bot cannot recreate them)
            if role_entry.get("is_bot_managed") or role_entry.get("is_integration"):
                continue

            # Use existing role if one with the same name already exists
            existing = discord.utils.get(guild.roles, name=name)
            if existing:
                role_map[name] = existing
                continue

            permissions_value = role_entry.get("permissions", 0)
            # Remove administrator permission (security)
            admin_permission = 1 << 3  # administrator bit
            if permissions_value & admin_permission:
                permissions_value &= ~admin_permission

            color_val = role_entry.get("color", 0)
            try:
                new_role = await guild.create_role(
                    name=name,
                    permissions=discord.Permissions(permissions_value),
                    color=discord.Color(color_val),
                    hoist=role_entry.get("hoist", False),
                    mentionable=role_entry.get("mentionable", False),
                    reason="Sunucu yedek geri yükleme",
                )
                role_map[name] = new_role
                await asyncio.sleep(0.5)  # Rate limit protection
            except discord.Forbidden:
                log.warning("Rol oluşturulamadı: %s (yetki yok)", name)
                continue
            except Exception as e:
                log.warning("Rol oluşturulamadı %s: %s", name, e)
                continue

        return role_map

    async def _restore_everyone_permissions(self, guild: discord.Guild, roles_data: list):
        """Update the @everyone role permissions."""
        for role_entry in roles_data:
            if role_entry.get("is_default") or role_entry["name"] == "@everyone":
                perms_value = role_entry.get("permissions", 0)
                # Remove admin bit - security
                perms_value &= ~(1 << 3)
                try:
                    await guild.default_role.edit(
                        permissions=discord.Permissions(perms_value),
                        color=discord.Color(role_entry.get("color", 0)),
                        hoist=role_entry.get("hoist", False),
                        mentionable=role_entry.get("mentionable", False),
                        reason="Sunucu yedek geri yükleme - @everyone izinleri",
                    )
                except Exception as e:
                    log.warning("Cannot edit @everyone: %s", e)
                break

    async def _restore_categories(
        self, guild: discord.Guild, categories_data: list, role_map: dict
    ) -> dict:
        """Create categories and return an old-name -> new-category-ID map."""
        category_map = {}

        for cat_entry in categories_data:
            name = cat_entry["name"]

            # Use existing category if one with the same name exists
            existing = discord.utils.get(guild.categories, name=name)
            if existing:
                category_map[name] = existing
                continue

            overwrites = self._build_overwrites(cat_entry.get("permission_overwrites", []), role_map)

            try:
                new_cat = await guild.create_category(
                    name=name,
                    overwrites=overwrites,
                    reason="Sunucu yedek geri yükleme",
                )
                category_map[name] = new_cat
                await asyncio.sleep(0.5)
            except Exception as e:
                log.warning("Kategori oluşturulamadı %s: %s", name, e)
                continue

        return category_map

    async def _restore_channels(
        self,
        guild: discord.Guild,
        channels_data: list,
        role_map: dict,
        category_map: dict,
    ):
        """Create channels and apply permissions."""
        for ch_entry in channels_data:
            name = ch_entry["name"]
            ch_type = discord.ChannelType(ch_entry["type"])
            category_name = ch_entry.get("category_name")
            category = category_map.get(category_name) if category_name else None

            overwrites = self._build_overwrites(ch_entry.get("permission_overwrites", []), role_map)

            try:
                if ch_type in (discord.ChannelType.text, discord.ChannelType.news):
                    topic = ch_entry.get("topic") or ""
                    nsfw = ch_entry.get("nsfw", False)
                    slowmode = ch_entry.get("slowmode_delay", 0)

                    # Create normal text channel first, then convert to news if needed
                    new_ch = await guild.create_text_channel(
                        name=name,
                        topic=topic,
                        nsfw=nsfw,
                        slowmode_delay=slowmode,
                        category=category,
                        overwrites=overwrites if overwrites else None,
                        reason="Sunucu yedek geri yükleme",
                    )
                    # Convert to news channel if it was one
                    if ch_type == discord.ChannelType.news:
                        try:
                            await new_ch.edit(type=discord.ChannelType.news)
                        except Exception:
                            log.warning("Kanal news'e dönüştürülemedi: %s", name)

                elif ch_type == discord.ChannelType.voice:
                    bitrate = ch_entry.get("bitrate")
                    user_limit = ch_entry.get("user_limit", 0)

                    # Check bitrate limit (depends on server boost level)
                    max_bitrate = guild.bitrate_limit
                    if bitrate and bitrate > max_bitrate:
                        bitrate = max_bitrate

                    new_ch = await guild.create_voice_channel(
                        name=name,
                        bitrate=bitrate,
                        user_limit=user_limit,
                        category=category,
                        overwrites=overwrites if overwrites else None,
                        reason="Sunucu yedek geri yükleme",
                    )

                elif ch_type == discord.ChannelType.stage_voice:
                    new_ch = await guild.create_stage_channel(
                        name=name,
                        topic=ch_entry.get("topic") or "",
                        bitrate=ch_entry.get("bitrate"),
                        user_limit=ch_entry.get("user_limit", 0),
                        category=category,
                        overwrites=overwrites if overwrites else None,
                        reason="Sunucu yedek geri yükleme",
                    )

                elif ch_type == discord.ChannelType.forum:
                    new_ch = await guild.create_forum_channel(
                        name=name,
                        topic=ch_entry.get("topic") or "",
                        nsfw=ch_entry.get("nsfw", False),
                        category=category,
                        overwrites=overwrites if overwrites else None,
                        reason="Sunucu yedek geri yükleme",
                    )

                elif ch_type == discord.ChannelType.category:
                    # Already processed
                    continue

                else:
                    log.warning("Desteklenmeyen kanal türü: %s -> %s", ch_type, name)
                    continue

                await asyncio.sleep(0.5)

            except discord.Forbidden:
                log.warning("Kanal oluşturulamadı: %s (yetki yok)", name)
                continue
            except Exception as e:
                log.warning("Kanal oluşturulamadı %s: %s", name, e)
                continue

    async def _fix_role_positions(self, guild: discord.Guild, role_map: dict, roles_data: list):
        """Adjust role positions to match the original order."""
        # Create role object -> position map
        role_positions = {}
        for role_entry in roles_data:
            name = role_entry["name"]
            role = role_map.get(name)
            if role:
                role_positions[role] = role_entry["position"]

        if not role_positions:
            return

        try:
            # Call edit_role_positions({role: position, ...}) as dict
            await guild.edit_role_positions(role_positions)
            await asyncio.sleep(0.5)
        except discord.Forbidden:
            log.warning("Rol sıralaması düzeltilemedi: Yetki yok - bot rolü yeniden sıralanacak rollerin üstünde olmalı")
        except Exception as e:
            log.warning("Rol sıralaması düzeltilemedi: %s", e)

    def _build_overwrites(self, overwrites_data: list, role_map: dict) -> dict:
        """Convert permission overwrite data to Discord objects."""
        overwrites = {}
        for ow_entry in overwrites_data:
            ow_type = ow_entry.get("type")
            name = ow_entry.get("name", "")
            allow_val = ow_entry.get("allow", 0)
            deny_val = ow_entry.get("deny", 0)

            # Match by role name
            target = role_map.get(name) if ow_type == "role" else None
            if not target and ow_type == "role":
                # Try to find a role with this name directly on the server
                target = discord.utils.get(role_map.values(), name=name)

            if target:
                allow_perms = discord.Permissions(allow_val)
                deny_perms = discord.Permissions(deny_val)

                ow = discord.PermissionOverwrite()
                for perm_name in discord.Permissions.VALID_FLAGS:
                    if getattr(allow_perms, perm_name):
                        setattr(ow, perm_name, True)
                    elif getattr(deny_perms, perm_name):
                        setattr(ow, perm_name, False)
                    # Otherwise keep None (inherit/neutral)

                overwrites[target] = ow

        return overwrites

    # ------------------------------------------
    # FILE OPERATIONS
    # ------------------------------------------

    def _list_backups(self) -> list:
        """List all available backups."""
        _ensure_backup_dir()
        backups = []
        for fname in os.listdir(BACKUP_DIR):
            if fname.endswith(".json"):
                try:
                    with open(os.path.join(BACKUP_DIR, fname), "r", encoding="utf-8") as f:
                        data = json.load(f)
                    backups.append({
                        "backup_id": data.get("backup_id", fname),
                        "backup_name": data.get("backup_name", "İsimsiz"),
                        "guild_name": data.get("guild_name", "?"),
                        "guild_id": data.get("guild_id", "?"),
                        "created_at": data.get("created_at", "?"),
                        "role_count": len(data.get("roles", [])),
                        "category_count": len(data.get("categories", [])),
                        "channel_count": len(data.get("channels", [])),
                        "filename": fname,
                    })
                except Exception:
                    continue
        # Sort from newest to oldest
        backups.sort(key=lambda b: b.get("created_at", ""), reverse=True)
        return backups

    def _load_backup(self, backup_id: str) -> dict | None:
        """Load a backup by its ID."""
        _ensure_backup_dir()
        for fname in os.listdir(BACKUP_DIR):
            if fname.endswith(".json"):
                try:
                    with open(os.path.join(BACKUP_DIR, fname), "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if data.get("backup_id") == backup_id:
                        return data
                except Exception:
                    continue
        return None

    def _delete_backup(self, backup_id: str) -> bool:
        """Delete a backup by its ID."""
        _ensure_backup_dir()
        for fname in os.listdir(BACKUP_DIR):
            if fname.endswith(".json"):
                try:
                    with open(os.path.join(BACKUP_DIR, fname), "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if data.get("backup_id") == backup_id:
                        os.remove(os.path.join(BACKUP_DIR, fname))
                        return True
                except Exception:
                    continue
        return False


# ==========================================
# CONFIRMATION BUTTON (RESTORE CONFIRMATION)
# ==========================================

class ConfirmRestoreView(discord.ui.View):
    def __init__(self, cog: ServerBackup, backup: dict, target_guild: discord.Guild, author: discord.User):
        super().__init__(timeout=60)
        self.cog = cog
        self.backup = backup
        self.target_guild = target_guild
        self.author = author

    @discord.ui.button(label="✅ Geri Yüklemeyi Onayla", style=discord.ButtonStyle.danger, emoji="⚠️")
    async def confirm_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("❌ Bu işlemi sadece komutu kullanan kişi onaylayabilir.", ephemeral=True)
            return

        # Disable the button
        self.disable_all_items()
        await interaction.response.edit_message(view=self)

        # Start the restore
        await self.cog._execute_restore(interaction, self.backup, self.target_guild)

    @discord.ui.button(label="❌ İptal", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user.id != self.author.id:
            await interaction.response.send_message("❌ Bu işlemi sadece komutu kullanan kişi iptal edebilir.", ephemeral=True)
            return

        self.disable_all_items()
        await interaction.response.edit_message(content="❌ Geri yükleme iptal edildi.", embed=None, view=self)

    async def on_timeout(self):
        self.disable_all_items()
        # We cannot update the message without an interaction context


def setup(bot: discord.Bot):
    bot.add_cog(ServerBackup(bot))
