import discord
from discord.ext import commands
from discord.commands import SlashCommandGroup, Option
import json
import os
import datetime
import asyncio
import string
import random
import re
import threading
from typing import Optional, List, Dict
# ==========================================
# 1. DATABASE CONFIGURATION
# ==========================================
DB_FILE = "database.json"
DB_LOCK = threading.RLock()
DEFAULT_DB = {
    "badwords": [],
    "bypass_roles": [],
    "bypass_channels": [],
    "warnings": {},
    "cases": [],
    "automod": {
        "enabled": True,
        "anti_spam": True,
        "anti_raid": True,
        "delete_links": True
    },
    "raid_cache": {},
    "spam_cache": {},
    "log_channel": None
}
def generate_id(length=6) -> str:
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))
class Database:
    @staticmethod
    def load() -> dict:
        with DB_LOCK:
            db = {}
            if os.path.exists(DB_FILE):
                try:
                    with open(DB_FILE, "r", encoding="utf-8") as f:
                        db = json.load(f)
                except (json.JSONDecodeError, OSError):
                    # Try to load from backup if main file is corrupted
                    backup_file = DB_FILE + ".bak"
                    if os.path.exists(backup_file):
                        try:
                            with open(backup_file, "r", encoding="utf-8") as f:
                                db = json.load(f)
                        except (json.JSONDecodeError, OSError):
                            db = {}

            changed = False
            for key, value in DEFAULT_DB.items():
                if key not in db:
                    db[key] = value.copy() if isinstance(value, (list, dict)) else value
                    changed = True
            if changed or not os.path.exists(DB_FILE):
                Database.save(db)
            return db

    @staticmethod
    def save(db: dict):
        with DB_LOCK:
            backup_file = DB_FILE + ".bak"
            if os.path.exists(DB_FILE):
                try:
                    os.replace(DB_FILE, backup_file)
                except OSError:
                    pass  # Ignore backup failure
            tmp_file = DB_FILE + ".tmp"
            try:
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(db, f, indent=4, ensure_ascii=False)
                os.replace(tmp_file, DB_FILE)
            except Exception as e:
                # Restore from backup if save fails
                if os.path.exists(backup_file):
                    try:
                        os.replace(backup_file, DB_FILE)
                    except OSError:
                        pass
                raise e
# ==========================================
# 2. UI / MODALS & VIEWS (DASHBOARD)
# ==========================================
class WordModal(discord.ui.Modal):
    def __init__(self, title: str, key: str):
        super().__init__(title=title)
        self.key = key
        self.word = discord.ui.InputText(
            label="Kelimeyi girin",
            placeholder="Filtrelenecek kelimeyi yazın...",
            required=True
        )
        self.add_item(self.word)
    async def callback(self, interaction: discord.Interaction):
        db = Database.load()
        word = self.word.value.lower().strip()
        if word not in db[self.key]:
            db[self.key].append(word)
            Database.save(db)
            await interaction.response.send_message(f"✅ `{word}` listeye eklendi.", ephemeral=True)
        else:
            await interaction.response.send_message("⚠️ Bu kelime zaten listede mevcut.", ephemeral=True)
class RoleModal(discord.ui.Modal):
    def __init__(self, title: str, key: str):
        super().__init__(title=title)
        self.key = key
        self.role = discord.ui.InputText(
            label="Rol ID'sini girin",
            placeholder="Muaf tutulacak rol ID'sini yazın...",
            required=True
        )
        self.add_item(self.role)
    async def callback(self, interaction: discord.Interaction):
        db = Database.load()
        try:
            role_id = int(self.role.value.strip())
            if role_id not in db[self.key]:
                db[self.key].append(role_id)
                Database.save(db)
                await interaction.response.send_message(f"✅ Rol `<@&{role_id}>` muaf listesine eklendi.", ephemeral=True)
            else:
                await interaction.response.send_message("⚠️ Bu rol zaten muaf listesinde.", ephemeral=True)
        except ValueError:
            await interaction.response.send_message("❌ Geçersiz rol ID'si.", ephemeral=True)
class ChannelModal(discord.ui.Modal):
    def __init__(self, title: str, key: str):
        super().__init__(title=title)
        self.key = key
        self.channel = discord.ui.InputText(
            label="Kanal ID'sini girin",
            placeholder="Muaf tutulacak veya log kanalı yapılacak ID...",
            required=True
        )
        self.add_item(self.channel)
    async def callback(self, interaction: discord.Interaction):
        db = Database.load()
        try:
            channel_id = int(self.channel.value.strip())
            if self.key == "log_channel":
                db[self.key] = channel_id
                Database.save(db)
                await interaction.response.send_message(f"✅ Log kanalı `<#{channel_id}>` olarak ayarlandı.", ephemeral=True)
            else:
                if channel_id not in db[self.key]:
                    db[self.key].append(channel_id)
                    Database.save(db)
                    await interaction.response.send_message(f"✅ Kanal `<#{channel_id}>` muaf listesine eklendi.", ephemeral=True)
                else:
                    await interaction.response.send_message("⚠️ Bu kanal zaten muaf listesinde.", ephemeral=True)
        except ValueError:
            await interaction.response.send_message("❌ Geçersiz kanal ID'si.", ephemeral=True)
class RemoveSelect(discord.ui.Select):
    def __init__(self, key: str):
        db = Database.load()
        options = []
        items = db[key][:25]
        for item in items:
            if key == "badwords":
                label = item
            elif key in ["bypass_roles", "bypass_channels"]:
                label = f"<@&{item}>" if key == "bypass_roles" else f"<#{item}>"
                if len(label) > 100:  # Discord limit
                    label = str(item)
            else:
                label = str(item)
            options.append(discord.SelectOption(label=label, value=str(item)))
       
        if not options:
            options = [discord.SelectOption(label="Liste boş", value="__nothing__")]
           
        super().__init__(placeholder="Silmek istediğiniz öğeyi seçin...", options=options)
        self.key = key
    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "__nothing__":
            return await interaction.response.send_message("⚠️ Silinecek bir şey yok.", ephemeral=True)
           
        db = Database.load()
        selected = self.values[0]
        if selected in db[self.key]:
            db[self.key].remove(selected)
            Database.save(db)
            await interaction.response.send_message(f"❌ `{selected}` listeden kaldırıldı.", ephemeral=True)
        else:
            await interaction.response.send_message("⚠️ Öğe bulunamadı.", ephemeral=True)
class RemoveView(discord.ui.View):
    def __init__(self, key: str):
        super().__init__(timeout=120)
        self.add_item(RemoveSelect(key))
# -- Dashboard Components --
class DashboardMenu(discord.ui.Select):
    def __init__(self, cog):
        self.cog = cog
        options = [
            discord.SelectOption(label="Genel Durum", description="Bot ve moderasyon istatistikleri", value="status"),
            discord.SelectOption(label="AutoMod Ayarları", description="Spam, Baskın ve Link korumasını yönet", value="automod"),
            discord.SelectOption(label="Kelime Filtresi", description="Yasaklı kelime listesini düzenle", value="badwords"),
            discord.SelectOption(label="Muafiyet Ayarları", description="Muaf rol ve kanalları yönet", value="bypass"),
            discord.SelectOption(label="Log Ayarları", description="Moderasyon loglarını yapılandır", value="logs")
        ]
        super().__init__(placeholder="Bir kategori seçin...", options=options, row=0)
    async def callback(self, interaction: discord.Interaction):
        view = DashboardView(self.cog)
        view.children[0].placeholder = next(opt.label for opt in self.options if opt.value == self.values[0])
       
        if self.values[0] == "status":
            embed = self.cog.get_status_embed(interaction.guild)
        elif self.values[0] == "automod":
            embed = self.cog.get_automod_embed()
            view.add_item(ToggleAutomodBtn(label="Anti-Spam Aç/Kapat", key="anti_spam", style=discord.ButtonStyle.primary, row=1))
            view.add_item(ToggleAutomodBtn(label="Anti-Baskın Aç/Kapat", key="anti_raid", style=discord.ButtonStyle.primary, row=1))
            view.add_item(ToggleAutomodBtn(label="Link Koruması Aç/Kapat", key="delete_links", style=discord.ButtonStyle.primary, row=1))
            view.add_item(ToggleAutomodBtn(label="Tümünü Aç/Kapat", key="enabled", style=discord.ButtonStyle.danger, row=2))
        elif self.values[0] == "badwords":
            embed = self.cog.get_badwords_embed()
            view.add_item(BadwordBtn(label="Kelime Ekle", style=discord.ButtonStyle.success, action="add", row=1))
            view.add_item(BadwordBtn(label="Kelime Sil", style=discord.ButtonStyle.danger, action="remove", row=1))
        elif self.values[0] == "bypass":
            embed = self.cog.get_bypass_embed()
            view.add_item(BypassBtn(label="Muaf Rol Ekle", style=discord.ButtonStyle.success, action="add_role", row=1))
            view.add_item(BypassBtn(label="Muaf Rol Çıkar", style=discord.ButtonStyle.danger, action="remove_role", row=1))
            view.add_item(BypassBtn(label="Muaf Kanal Ekle", style=discord.ButtonStyle.success, action="add_channel", row=2))
            view.add_item(BypassBtn(label="Muaf Kanal Çıkar", style=discord.ButtonStyle.danger, action="remove_channel", row=2))
        elif self.values[0] == "logs":
            embed = self.cog.get_logs_embed(interaction.guild)
            view.add_item(LogBtn(label="Log Kanalı Ayarla", style=discord.ButtonStyle.primary, row=1))
            view.add_item(LogBtn(label="Log Kanalını Sıfırla", style=discord.ButtonStyle.danger, row=1))
        await interaction.response.edit_message(embed=embed, view=view)
class ToggleAutomodBtn(discord.ui.Button):
    def __init__(self, label: str, key: str, style: discord.ButtonStyle, row: int):
        super().__init__(label=label, style=style, row=row)
        self.key = key
    async def callback(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            return await interaction.response.send_message("❌ `Sunucuyu Yönet` yetkiniz yok.", ephemeral=True)
           
        db = Database.load()
        current = db["automod"].get(self.key, False)
        db["automod"][self.key] = not current
        Database.save(db)
       
        # Refresh
        view = self.view
        embed = view.cog.get_automod_embed()
        await interaction.response.edit_message(embed=embed, view=view)
class BadwordBtn(discord.ui.Button):
    def __init__(self, label: str, style: discord.ButtonStyle, action: str, row: int):
        super().__init__(label=label, style=style, row=row)
        self.action = action
    async def callback(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_messages:
            return await interaction.response.send_message("❌ `Mesajları Yönet` yetkiniz yok.", ephemeral=True)
           
        if self.action == "add":
            await interaction.response.send_modal(WordModal("Yasaklı Kelime Ekle", "badwords"))
        elif self.action == "remove":
            await interaction.response.send_message("Silmek istediğiniz kelimeyi seçin:", view=RemoveView("badwords"), ephemeral=True)
class BypassBtn(discord.ui.Button):
    def __init__(self, label: str, style: discord.ButtonStyle, action: str, row: int):
        super().__init__(label=label, style=style, row=row)
        self.action = action
    async def callback(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            return await interaction.response.send_message("❌ `Sunucuyu Yönet` yetkiniz yok.", ephemeral=True)
           
        if self.action == "add_role":
            await interaction.response.send_modal(RoleModal("Muaf Rol Ekle", "bypass_roles"))
        elif self.action == "remove_role":
            await interaction.response.send_message("Muaflıktan çıkarmak istediğiniz rolü seçin:", view=RemoveView("bypass_roles"), ephemeral=True)
        elif self.action == "add_channel":
            await interaction.response.send_modal(ChannelModal("Muaf Kanal Ekle", "bypass_channels"))
        elif self.action == "remove_channel":
            await interaction.response.send_message("Muaflıktan çıkarmak istediğiniz kanalı seçin:", view=RemoveView("bypass_channels"), ephemeral=True)
class LogBtn(discord.ui.Button):
    def __init__(self, label: str, style: discord.ButtonStyle, row: int):
        super().__init__(label=label, style=style, row=row)
    async def callback(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            return await interaction.response.send_message("❌ `Sunucuyu Yönet` yetkiniz yok.", ephemeral=True)
           
        if self.label == "Log Kanalı Ayarla":
            await interaction.response.send_modal(ChannelModal("Log Kanalı Ayarla", "log_channel"))
        elif self.label == "Log Kanalını Sıfırla":
            db = Database.load()
            db["log_channel"] = None
            Database.save(db)
            await interaction.response.send_message("✅ Log kanalı sıfırlandı.", ephemeral=True)
class DashboardView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog
        self.add_item(DashboardMenu(cog))

# ==========================================
# UNBAN BUTTON VIEW
# ==========================================
class BanView(discord.ui.View):
    def __init__(self, banned_user_id: int, moderator_id: int, reason: str):
        super().__init__(timeout=300)  # 5 dakika
        self.banned_user_id = banned_user_id
        self.moderator_id = moderator_id
        self.reason = reason

    @discord.ui.button(label="Yasağı Kaldır", style=discord.ButtonStyle.danger, emoji="🔓")
    async def unban_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user.id != self.moderator_id:
            await interaction.response.send_message("❌ Bu işlemi sadece yasaklayan yetkili yapabilir.", ephemeral=True)
            return

        if not interaction.user.guild_permissions.ban_members:
            await interaction.response.send_message("❌ Üyeleri Yasakla yetkiniz yok.", ephemeral=True)
            return

        try:
            user = await interaction.client.fetch_user(self.banned_user_id)
            await interaction.guild.unban(user, reason=f"{interaction.user}: Yasağı kaldır butonu - Sebep: {self.reason}")
            button.disabled = True
            button.label = "Yasak Kaldırıldı"
            button.style = discord.ButtonStyle.success
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(f"✅ `{user}` kullanıcısının yasağı kaldırıldı.", ephemeral=True)
        except discord.NotFound:
            await interaction.response.send_message("❌ Bu kullanıcı artık yasaklı değil.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("❌ Yasağı kaldırmak için yetkim yok.", ephemeral=True)


class TimeoutView(discord.ui.View):
    def __init__(self, member_id: int, moderator_id: int, reason: str):
        super().__init__(timeout=300)
        self.member_id = member_id
        self.moderator_id = moderator_id
        self.reason = reason

    @discord.ui.button(label="Susturmayı Kaldır", style=discord.ButtonStyle.primary, emoji="🔊")
    async def untimeout_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user.id != self.moderator_id:
            await interaction.response.send_message("❌ Bu işlemi sadece susturan yetkili yapabilir.", ephemeral=True)
            return

        if not interaction.user.guild_permissions.moderate_members:
            await interaction.response.send_message("❌ Üyeleri Yönet yetkiniz yok.", ephemeral=True)
            return

        member = interaction.guild.get_member(self.member_id)
        if not member:
            await interaction.response.send_message("❌ Kullanıcı artık sunucuda değil.", ephemeral=True)
            return

        try:
            await member.remove_timeout(reason=f"{interaction.user}: Susturma butonla kaldırıldı - Sebep: {self.reason}")
            button.disabled = True
            button.label = "Susturma Kaldırıldı"
            button.style = discord.ButtonStyle.success
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(f"✅ {member.mention} kullanıcısının susturması kaldırıldı.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("❌ Susturmayı kaldırmak için yetkim yok.", ephemeral=True)


class RoleAddView(discord.ui.View):
    def __init__(self, member_id: int, role_id: int, moderator_id: int, role_name: str):
        super().__init__(timeout=300)
        self.member_id = member_id
        self.role_id = role_id
        self.moderator_id = moderator_id
        self.role_name = role_name

    @discord.ui.button(label="Rolü Geri Al", style=discord.ButtonStyle.danger, emoji="↩️")
    async def undo_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user.id != self.moderator_id:
            await interaction.response.send_message("❌ Bu işlemi sadece rolü veren yetkili yapabilir.", ephemeral=True)
            return

        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("❌ Rolleri Yönet yetkiniz yok.", ephemeral=True)
            return

        member = interaction.guild.get_member(self.member_id)
        role = interaction.guild.get_role(self.role_id)
        if not member or not role:
            await interaction.response.send_message("❌ Kullanıcı veya rol artık mevcut değil.", ephemeral=True)
            return

        try:
            await member.remove_roles(role, reason=f"{interaction.user}: Rol butonla geri alındı - {self.role_name}")
            button.disabled = True
            button.label = "Rol Geri Alındı"
            button.style = discord.ButtonStyle.success
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(f"✅ {member.mention} kullanıcısından `{role.name}` rolü geri alındı.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("❌ Rolü geri almak için yetkim yok.", ephemeral=True)


class RoleRemoveView(discord.ui.View):
    def __init__(self, member_id: int, role_id: int, moderator_id: int, role_name: str):
        super().__init__(timeout=300)
        self.member_id = member_id
        self.role_id = role_id
        self.moderator_id = moderator_id
        self.role_name = role_name

    @discord.ui.button(label="Rolü Geri Ver", style=discord.ButtonStyle.success, emoji="↩️")
    async def undo_button(self, button: discord.ui.Button, interaction: discord.Interaction):
        if interaction.user.id != self.moderator_id:
            await interaction.response.send_message("❌ Bu işlemi sadece rolü çıkaran yetkili yapabilir.", ephemeral=True)
            return

        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("❌ Rolleri Yönet yetkiniz yok.", ephemeral=True)
            return

        member = interaction.guild.get_member(self.member_id)
        role = interaction.guild.get_role(self.role_id)
        if not member or not role:
            await interaction.response.send_message("❌ Kullanıcı veya rol artık mevcut değil.", ephemeral=True)
            return

        try:
            await member.add_roles(role, reason=f"{interaction.user}: Rol butonla geri verildi - {self.role_name}")
            button.disabled = True
            button.label = "Rol Geri Verildi"
            button.style = discord.ButtonStyle.success
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(f"✅ {member.mention} kullanıcısına `{role.name}` rolü geri verildi.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("❌ Rolü geri vermek için yetkim yok.", ephemeral=True)

# ==========================================
# 3. MODERATION COG
# ==========================================
class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
    automod = SlashCommandGroup("automod", "Prompt Kıraathanesi için gelişmiş AutoMod ayarları")
    warn_group = SlashCommandGroup("warn", "Prompt Kıraathanesi için uyarı sistemi komutları")
    role_group = SlashCommandGroup("role", "Prompt Kıraathanesi için rol yönetim komutları")
    # ---------------- DASHBOARD EMBEDS ---------------- #
    def get_status_embed(self, guild: discord.Guild) -> discord.Embed:
        db = Database.load()
        cases_count = len(db.get("cases", []))
        warns_count = sum(len(w) for w in db.get("warnings", {}).values())
       
        embed = discord.Embed(title="Prompt Kıraathanesi Moderasyon Paneli - Genel Durum", color=discord.Color.blurple())
        embed.add_field(name="Toplam Vaka", value=f"`{cases_count}` Vaka", inline=True)
        embed.add_field(name="Aktif Uyarılar", value=f"`{warns_count}` Uyarı", inline=True)
        embed.add_field(name="Filtreli Kelimeler", value=f"`{len(db.get('badwords', []))}` Kelime", inline=True)
        return embed
    def get_automod_embed(self) -> discord.Embed:
        db = Database.load()
        am = db.get("automod", {})
       
        embed = discord.Embed(title="AutoMod Ayarları", color=discord.Color.orange())
        status = "✅ Aktif" if am.get("enabled", True) else "❌ Devre Dışı"
        embed.description = f"**Genel Durum:** {status}\n\nHer sistemi ayrı ayrı açıp kapatmak için aşağıdaki butonları kullanın."
       
        embed.add_field(name="Anti-Spam", value="🟢 Aktif" if am.get("anti_spam", True) else "🔴 Devre Dışı", inline=True)
        embed.add_field(name="Anti-Baskın", value="🟢 Aktif" if am.get("anti_raid", True) else "🔴 Devre Dışı", inline=True)
        embed.add_field(name="Discord Davet Koruması", value="🟢 Aktif" if am.get("delete_links", False) else "🔴 Devre Dışı", inline=True)
        return embed
    def get_badwords_embed(self) -> discord.Embed:
        db = Database.load()
        words = db.get("badwords", [])
       
        embed = discord.Embed(title="Kelime Filtresi", color=discord.Color.red())
        if not words:
            embed.description = "Kara listede henüz bir kelime yok."
        else:
            word_list = ", ".join([f"`{w}`" for w in words[:40]])
            if len(words) > 40:
                word_list += f" ... ve {len(words)-40} kelime daha."
            embed.description = word_list
        return embed
    def get_bypass_embed(self) -> discord.Embed:
        db = Database.load()
        roles = db.get("bypass_roles", [])
        channels = db.get("bypass_channels", [])
       
        embed = discord.Embed(title="Muafiyet Ayarları", color=discord.Color.orange())
        embed.description = "AutoMod'dan muaf tutulan rol ve kanalları yönetin."
       
        role_list = ", ".join([f"<@&{r}>" for r in roles[:10]]) if roles else "Hiçbiri"
        if len(roles) > 10:
            role_list += f" ... ve {len(roles)-10} rol daha."
        embed.add_field(name="Muaf Roller", value=role_list, inline=False)
       
        channel_list = ", ".join([f"<#{c}>" for c in channels[:10]]) if channels else "Hiçbiri"
        if len(channels) > 10:
            channel_list += f" ... ve {len(channels)-10} kanal daha."
        embed.add_field(name="Muaf Kanallar", value=channel_list, inline=False)
        return embed
    def get_logs_embed(self, guild: discord.Guild) -> discord.Embed:
        db = Database.load()
        log_channel_id = db.get("log_channel")
        log_channel = guild.get_channel(log_channel_id) if log_channel_id else None
       
        embed = discord.Embed(title="Log Ayarları", color=discord.Color.blue())
        embed.description = "Moderasyon işlemlerinin kaydedileceği kanalı yapılandırın."
        embed.add_field(name="Log Kanalı", value=log_channel.mention if log_channel else "Ayarlanmamış (yedek: mod-logs)", inline=False)
        return embed
    # ---------------- HELPERS ---------------- #
    async def ensure_log_channel(self, guild: discord.Guild):
        db = Database.load()
        log_channel_id = db.get("log_channel")
        if log_channel_id:
            channel = guild.get_channel(log_channel_id)
            if channel:
                return channel

        channel = discord.utils.get(guild.text_channels, name="mod-logs")
        if channel:
            return channel

        try:
            return await guild.create_text_channel("mod-logs")
        except discord.Forbidden:
            return None
    async def log(self, guild, action: str, target, moderator=None, reason="Belirtilmedi", extra_fields=None):
        db = Database.load()
        db.setdefault("cases", [])
        case_id = len(db["cases"]) + 1
        case_data = {
            "id": case_id,
            "action": action,
            "target": str(target),
            "target_id": getattr(target, "id", None),
            "moderator": str(moderator) if moderator else "SİSTEM",
            "reason": reason,
            "time": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        }
        if extra_fields:
            case_data["extra"] = extra_fields
        db["cases"].append(case_data)
        Database.save(db)
        if not guild: return case_id
        channel = await self.ensure_log_channel(guild)
        if not channel: return case_id
        colors = {
            "WARN": discord.Color.gold(),
            "UNWARN": discord.Color.green(),
            "BAN": discord.Color.dark_red(),
            "UNBAN": discord.Color.green(),
            "KICK": discord.Color.red(),
            "TIMEOUT": discord.Color.orange(),
            "UNTIMEOUT": discord.Color.green(),
            "PURGE": discord.Color.blurple(),
            "NUKE": discord.Color.dark_theme(),
            "LOCK": discord.Color.red(),
            "UNLOCK": discord.Color.green(),
            "ROLE ADD": discord.Color.green(),
            "ROLE REMOVE": discord.Color.red()
        }
        embed = discord.Embed(
            title=f"Case #{case_id} • {action}",
            color=colors.get(action, discord.Color.default()),
            timestamp=datetime.datetime.utcnow()
        )
       
        target_mention = target.mention if hasattr(target, "mention") else str(target)
        mod_mention = moderator.mention if hasattr(moderator, "mention") else str(moderator)
        embed.add_field(name="Hedef", value=f"{target_mention} (`{getattr(target, 'id', 'N/A')}`)", inline=True)
        embed.add_field(name="Yetkili", value=mod_mention, inline=True)
        embed.add_field(name="Sebep", value=reason, inline=False)
        if extra_fields:
            for name, value in extra_fields.items():
                embed.add_field(name=name, value=str(value), inline=True)
        try:
            await channel.send(embed=embed)
        except discord.Forbidden:
            pass
           
        return case_id
    def can_target(self, moderator: discord.Member, target: discord.Member, guild_me: discord.Member):
        if target == moderator:
            return False, "❌ Kendinize işlem uygulayamazsınız."
        if target == guild_me:
            return False, "❌ Kendime işlem uygulayamam."
        if target.top_role >= moderator.top_role and moderator != moderator.guild.owner:
            return False, "❌ Hedefin rolü sizinkine eşit veya daha yüksek."
        if target.top_role >= guild_me.top_role:
            return False, "❌ Benim rolüm bu kişiye işlem yapmak için yeterince yüksek değil."
        return True, None
    # ---------------- DASHBOARD COMMAND ---------------- #
    @commands.slash_command(name="dashboard", description="Prompt Kıraathanesi moderasyon ve AutoMod kontrol panelini açar.")
    @commands.has_permissions(manage_guild=True)
    async def dashboard_cmd(self, ctx):
        embed = self.get_status_embed(ctx.guild)
        await ctx.respond(embed=embed, view=DashboardView(self))
    # ---------------- WARNING SYSTEM ---------------- #
    @warn_group.command(name="add", description="Bir üyeyi uyarır.")
    @commands.has_permissions(moderate_members=True)
    async def warn_add(self, ctx, member: discord.Member, reason: Option(str, "Uyarı sebebi", required=False, default="Sebep belirtilmedi")):
        if member.bot:
            return await ctx.respond("❌ Botlar uyarılamaz.", ephemeral=True)
        ok, msg = self.can_target(ctx.author, member, ctx.guild.me)
        if not ok:
            return await ctx.respond(msg, ephemeral=True)
        db = Database.load()
        uid = str(member.id)
        db["warnings"].setdefault(uid, [])
       
        warn_id = generate_id()
        warning_data = {
            "id": warn_id,
            "moderator": ctx.author.id,
            "reason": reason,
            "time": int(datetime.datetime.utcnow().timestamp())
        }
       
        db["warnings"][uid].append(warning_data)
        warning_count = len(db["warnings"][uid])
        Database.save(db)
        await self.log(ctx.guild, "WARN", member, ctx.author, reason, {"Warning ID": warn_id, "Total": warning_count})
        # Auto-Punish Logic (3 Warnings = 15 min Timeout)
        timed_out = False
        if warning_count >= 3:
            try:
                if hasattr(member, "timeout_for"):
                    await member.timeout_for(datetime.timedelta(minutes=15), reason="3 Uyarı Sınırına Ulaşıldı")
                elif hasattr(member, "timeout"):
                    await member.timeout(datetime.timedelta(minutes=15), reason="3 Uyarı Sınırına Ulaşıldı")
                else:
                    raise AttributeError("Member timeout API not found")
                await self.log(ctx.guild, "AUTO TIMEOUT", member, "SİSTEM", "3 Uyarı sınırına ulaşıldı", {"Süre": "15 Dakika"})
                timed_out = True
            except (discord.Forbidden, AttributeError):
                pass
        embed = discord.Embed(title="Uyarı Verildi", color=discord.Color.gold(), timestamp=datetime.datetime.utcnow())
        embed.add_field(name="Üye", value=member.mention, inline=True)
        embed.add_field(name="Yetkili", value=ctx.author.mention, inline=True)
        embed.add_field(name="Sebep", value=reason, inline=False)
        embed.add_field(name="Uyarı ID", value=f"`{warn_id}`", inline=True)
        embed.add_field(name="Toplam Uyarı", value=str(warning_count), inline=True)
       
        if timed_out:
            embed.set_footer(text="Kullanıcı 3 uyarı sınırına ulaştığı için 15 dakika susturuldu.")
        await ctx.respond(embed=embed)
       
        try:
            await member.send(f"**{ctx.guild.name}** sunucusunda uyarıldınız.\nSebep: `{reason}`")
        except discord.Forbidden:
            pass
    @warn_group.command(name="list", description="Bir üyenin uyarılarını listeler.")
    @commands.has_permissions(moderate_members=True)
    async def warn_list(self, ctx, member: discord.Member):
        db = Database.load()
        warns = db["warnings"].get(str(member.id), [])
        embed = discord.Embed(title=f"Uyarı Kayıtları: {member}", color=discord.Color.blue())
       
        if not warns:
            embed.description = "Bu kullanıcının hiç uyarısı yok. Temiz sicil!"
        else:
            for w in warns[-10:]: # Only show the last 10 warnings
                mod = ctx.guild.get_member(w['moderator'])
                mod_name = mod.mention if mod else f"Bilinmeyen (`{w['moderator']}`)"
                date_str = f"<t:{w['time']}:R>"
                embed.add_field(
                    name=f"ID: {w['id']} | {date_str}",
                    value=f"**Sebep:** {w['reason']}\n**Yetkili:** {mod_name}",
                    inline=False
                )
            embed.set_footer(text=f"Toplam {len(warns)} uyarı gösteriliyor (En fazla 10 tanesi).")
        await ctx.respond(embed=embed)
    @warn_group.command(name="remove", description="ID'ye göre belirli bir uyarıyı siler.")
    @commands.has_permissions(moderate_members=True)
    async def warn_remove(self, ctx, member: discord.Member, warn_id: Option(str, "Silinecek uyarının ID'si")):
        db = Database.load()
        uid = str(member.id)
        warns = db["warnings"].get(uid, [])
        if not warns:
            return await ctx.respond("❌ Bu kullanıcının hiç uyarısı yok.", ephemeral=True)
        found_warn = None
        for i, w in enumerate(warns):
            if w["id"] == warn_id:
                found_warn = warns.pop(i)
                break
        if not found_warn:
            return await ctx.respond(f"❌ `{warn_id}` ID'li bir uyarı bulunamadı.", ephemeral=True)
        if warns:
            db["warnings"][uid] = warns
        else:
            db["warnings"].pop(uid, None)
        Database.save(db)
        await self.log(ctx.guild, "UNWARN", member, ctx.author, f"Uyarı Silindi ID: {warn_id}", {"Silinen Sebep": found_warn['reason']})
        embed = discord.Embed(title="Uyarı Silindi", color=discord.Color.green())
        embed.description = f"`{warn_id}` ID'li uyarı {member.mention} kullanıcısından silindi."
        await ctx.respond(embed=embed)
    @warn_group.command(name="clear", description="Bir üyenin TÜM uyarılarını temizler.")
    @commands.has_permissions(administrator=True)
    async def warn_clear(self, ctx, member: discord.Member):
        db = Database.load()
        uid = str(member.id)
       
        if uid not in db["warnings"]:
            return await ctx.respond("❌ Bu kullanıcının temizlenecek uyarısı yok.", ephemeral=True)
           
        count = len(db["warnings"][uid])
        db["warnings"].pop(uid, None)
        Database.save(db)
       
        await self.log(ctx.guild, "CLEAR WARNS", member, ctx.author, "Tüm uyarılar temizlendi", {"Temizlenen Uyarı": count})
        await ctx.respond(f"✅ {member.mention} kullanıcısının tüm uyarıları ({count}) başarıyla temizlendi.")
    # ---------------- ROLE MANAGEMENT ---------------- #
    @role_group.command(name="add", description="Bir üyeye rol ekler.")
    @commands.has_permissions(manage_roles=True)
    async def role_add(self, ctx, member: discord.Member, role: discord.Role):
        if role >= ctx.author.top_role and ctx.author != ctx.guild.owner:
            return await ctx.respond("❌ Kendi rolünüzden daha yüksek bir rolü veremezsiniz.", ephemeral=True)
        if role >= ctx.guild.me.top_role:
            return await ctx.respond("❌ Bu rolü veremem, benim rolümden yüksek.", ephemeral=True)
        try:
            await member.add_roles(role)
            embed = discord.Embed(title="Rol Eklendi", color=discord.Color.green(), timestamp=datetime.datetime.utcnow())
            embed.add_field(name="Üye", value=member.mention, inline=True)
            embed.add_field(name="Rol", value=role.mention, inline=True)
            embed.add_field(name="Yetkili", value=ctx.author.mention, inline=True)
            await ctx.respond(embed=embed)
            await self.log(ctx.guild, "ROLE ADD", member, ctx.author, f"Rol eklendi: {role.name}", {"Rol": role.name})
            view = RoleAddView(member.id, role.id, ctx.author.id, role.name)
            await ctx.followup.send("⚡ Geri almak için aşağıdaki butonu kullanabilirsiniz.", view=view, ephemeral=True)
        except discord.Forbidden:
            await ctx.respond("❌ Bu rolü eklemek için yetkim yok.", ephemeral=True)
    @role_group.command(name="remove", description="Bir üyeden rol çıkarır.")
    @commands.has_permissions(manage_roles=True)
    async def role_remove(self, ctx, member: discord.Member, role: discord.Role):
        if role >= ctx.author.top_role and ctx.author != ctx.guild.owner:
            return await ctx.respond("❌ Kendi rolünüzden daha yüksek bir rolü çıkaramazsınız.", ephemeral=True)
        if role >= ctx.guild.me.top_role:
            return await ctx.respond("❌ Bu rolü çıkaramam, benim rolümden yüksek.", ephemeral=True)
        if role not in member.roles:
            return await ctx.respond("❌ Bu üyede bu rol bulunmuyor.", ephemeral=True)
        try:
            await member.remove_roles(role)
            embed = discord.Embed(title="Rol Çıkarıldı", color=discord.Color.red(), timestamp=datetime.datetime.utcnow())
            embed.add_field(name="Üye", value=member.mention, inline=True)
            embed.add_field(name="Rol", value=role.mention, inline=True)
            embed.add_field(name="Yetkili", value=ctx.author.mention, inline=True)
            await ctx.respond(embed=embed)
            await self.log(ctx.guild, "ROLE REMOVE", member, ctx.author, f"Rol çıkarıldı: {role.name}", {"Rol": role.name})
            view = RoleRemoveView(member.id, role.id, ctx.author.id, role.name)
            await ctx.followup.send("⚡ Geri almak için aşağıdaki butonu kullanabilirsiniz.", view=view, ephemeral=True)
        except discord.Forbidden:
            await ctx.respond("❌ Bu rolü çıkarmak için yetkim yok.", ephemeral=True)
    # ---------------- STANDARD MODERATION ---------------- #
    @commands.slash_command(name="ban", description="Bir üyeyi sunucudan yasaklar.")
    @commands.has_permissions(ban_members=True)
    async def ban_cmd(self, ctx, member: discord.Member, reason: Option(str, "Yasaklama sebebi", default="Belirtilmedi"), delete_days: Option(int, "Son N gündeki mesajları sil (0-7)", min_value=0, max_value=7, default=0)):
        ok, msg = self.can_target(ctx.author, member, ctx.guild.me)
        if not ok: return await ctx.respond(msg, ephemeral=True)
        try:
            await member.send(f"**{ctx.guild.name}** sunucusundan yasaklandınız.\nSebep: `{reason}`")
        except discord.Forbidden:
            pass
        try:
            await member.ban(reason=f"{ctx.author}: {reason}", delete_message_seconds=delete_days * 86400)
        except discord.Forbidden:
            return await ctx.respond("❌ Bu üyeyi yasaklamak için yetkim yok.", ephemeral=True)
        await self.log(ctx.guild, "BAN", member, ctx.author, reason, {"Silinen Mesaj (Gün)": delete_days})
        view = BanView(member.id, ctx.author.id, reason)
        await ctx.respond(f" {member.mention} sunucudan yasaklandı! Sebep: `{reason}`", view=view)
    @commands.slash_command(name="unban", description="ID ile bir kullanıcının yasağını kaldırır.")
    @commands.has_permissions(ban_members=True)
    async def unban_cmd(self, ctx, user_id: Option(str, "Kullanıcı ID'si"), reason: Option(str, "Yasak kaldırma sebebi", default="Belirtilmedi")):
        try:
            user = await self.bot.fetch_user(int(user_id))
            await ctx.guild.unban(user, reason=f"{ctx.author}: {reason}")
            await self.log(ctx.guild, "UNBAN", user, ctx.author, reason)
            await ctx.respond(f"✅ {user.mention} (`{user.id}`) kullanıcısının yasağı kaldırıldı.")
        except ValueError:
            await ctx.respond("❌ Geçersiz ID girdiniz.", ephemeral=True)
        except discord.NotFound:
            await ctx.respond("❌ Bu ID'ye sahip yasaklı bir kullanıcı bulunamadı.", ephemeral=True)
        except discord.Forbidden:
            await ctx.respond("❌ Bu işlemi yapmak için yetkim yok.", ephemeral=True)
    @commands.slash_command(name="kick", description="Bir üyeyi sunucudan atar.")
    @commands.has_permissions(kick_members=True)
    async def kick_cmd(self, ctx, member: discord.Member, reason: Option(str, "Atma sebebi", default="Belirtilmedi")):
        ok, msg = self.can_target(ctx.author, member, ctx.guild.me)
        if not ok: return await ctx.respond(msg, ephemeral=True)
        try:
            await member.send(f"**{ctx.guild.name}** sunucusundan atıldınız.\nSebep: `{reason}`")
        except discord.Forbidden:
            pass
        try:
            await member.kick(reason=f"{ctx.author}: {reason}")
        except discord.Forbidden:
            return await ctx.respond("❌ Bu üyeyi atmak için yetkim yok.", ephemeral=True)
        await self.log(ctx.guild, "KICK", member, ctx.author, reason)
        await ctx.respond(f" {member.mention} sunucudan atıldı! Sebep: `{reason}`")
    @commands.slash_command(name="timeout", description="Bir üyeyi belirtilen süre boyunca susturur.")
    @commands.has_permissions(moderate_members=True)
    async def timeout_cmd(self, ctx, member: discord.Member, minutes: Option(int, "Susturma süresi (Dakika)", min_value=1), reason: Option(str, "Sebep", default="Belirtilmedi")):
        ok, msg = self.can_target(ctx.author, member, ctx.guild.me)
        if not ok: return await ctx.respond(msg, ephemeral=True)
        try:
            duration = datetime.timedelta(minutes=minutes)
            await member.timeout_for(duration, reason=f"{ctx.author}: {reason}")
        except discord.Forbidden:
            return await ctx.respond("❌ Bu üyeyi susturmak için yetkim yok.", ephemeral=True)
        await self.log(ctx.guild, "TIMEOUT", member, ctx.author, reason, {"Süre": f"{minutes} dakika"})
        view = TimeoutView(member.id, ctx.author.id, reason)
        await ctx.respond(f" {member.mention} `{minutes}` dakika susturuldu. Sebep: `{reason}`", view=view)
    @commands.slash_command(name="untimeout", description="Bir üyenin susturmasını kaldırır.")
    @commands.has_permissions(moderate_members=True)
    async def untimeout_cmd(self, ctx, member: discord.Member, reason: Option(str, "Sebep", default="Belirtilmedi")):
        try:
            await member.remove_timeout(reason=f"{ctx.author}: {reason}")
        except discord.Forbidden:
            return await ctx.respond("❌ Bu işlemi yapmak için yetkim yok.", ephemeral=True)
        await self.log(ctx.guild, "UNTIMEOUT", member, ctx.author, reason)
        await ctx.respond(f" {member.mention} kullanıcısının susturması kaldırıldı.")
    # ---------------- CHANNEL MANAGEMENT ---------------- #
    @commands.slash_command(name="purge", description="Kanaldan toplu mesaj siler.")
    @commands.has_permissions(manage_messages=True)
    async def purge_cmd(self, ctx, amount: Option(int, "Silinecek mesaj sayısı", min_value=1, max_value=500), target: Option(discord.Member, "Sadece belirli bir üyenin mesajlarını sil", required=False) = None):
        await ctx.defer(ephemeral=True)
       
        def check(m):
            return m.author == target if target else True
        try:
            deleted = await ctx.channel.purge(limit=amount, check=check)
        except discord.Forbidden:
            return await ctx.followup.send("❌ Mesajları silmek için yetkim yok.", ephemeral=True)
        target_str = f" (kullanıcı: `{target}`)" if target else ""
        await self.log(ctx.guild, "PURGE", ctx.channel, ctx.author, f"{len(deleted)} mesaj silindi{target_str}")
        await ctx.followup.send(f" Başarıyla `{len(deleted)}` mesaj silindi.", ephemeral=True)
    @commands.slash_command(name="nuke", description="Kanalı siler ve bir kopyasını oluşturur (tüm mesajları temizler).")
    @commands.has_permissions(manage_channels=True)
    async def nuke_cmd(self, ctx, channel: Option(discord.TextChannel, "Hangi kanal?", required=False) = None):
        target_channel = channel or ctx.channel
       
        view = discord.ui.View(timeout=15)
        btn_yes = discord.ui.Button(label="Onayla", style=discord.ButtonStyle.danger)
       
        async def confirm_callback(interaction):
            if interaction.user != ctx.author:
                return await interaction.response.send_message("Sadece komutu kullanan kişi onaylayabilir.", ephemeral=True)
           
            await interaction.response.defer(ephemeral=True)
            pos = target_channel.position
            new_channel = await target_channel.clone(reason=f"Kanal Nuke işlemi: {ctx.author}")
            await new_channel.edit(position=pos)
            await target_channel.delete()
           
            await new_channel.send(f" Bu kanal {ctx.author.mention} tarafından sıfırlandı!\nhttps://tenor.com/view/explosion-mushroom-cloud-atomic-bomb-bomb-boom-gif-4464831")
            await self.log(ctx.guild, "NUKE", new_channel.name, ctx.author, "Kanal yeniden oluşturuldu")
            await interaction.followup.send(f"✅ {new_channel.mention} kanalı başarıyla sıfırlandı.", ephemeral=True)
        btn_yes.callback = confirm_callback
        view.add_item(btn_yes)
        await ctx.respond(f"⚠️ {target_channel.mention} kanalını tamamen sıfırlamak istediğinize emin misiniz?", view=view, ephemeral=True)
    @commands.slash_command(name="slowmode", description="Kanal için yavaş modu ayarlar.")
    @commands.has_permissions(manage_channels=True)
    async def slowmode_cmd(self, ctx, seconds: Option(int, "Saniye cinsinden yavaş mod (0 = kapat)", min_value=0, max_value=21600)):
        try:
            await ctx.channel.edit(slowmode_delay=seconds)
            state = f"`{seconds}` saniye" if seconds > 0 else "Kapalı"
            await ctx.respond(f" Bu kanalın yavaş modu: {state}")
        except discord.Forbidden:
            await ctx.respond("❌ Kanalı düzenlemek için yetkim yok.", ephemeral=True)
    # ---------------- LOGS / CASES ---------------- #
    @commands.slash_command(name="case", description="Belirli bir vakanın detaylarını gösterir.")
    @commands.has_permissions(moderate_members=True)
    async def case_cmd(self, ctx, case_id: Option(int, "Vaka Numarası")):
        db = Database.load()
        case_data = next((c for c in db.get("cases", []) if c["id"] == case_id), None)
        if not case_data:
            return await ctx.respond("❌ Vaka bulunamadı.", ephemeral=True)
        embed = discord.Embed(title=f"Vaka #{case_data['id']}", color=discord.Color.light_grey())
        embed.add_field(name="İşlem", value=case_data["action"], inline=True)
        embed.add_field(name="Hedef", value=f"{case_data['target']} (`{case_data.get('target_id', 'N/A')}`)", inline=True)
        embed.add_field(name="Yetkili", value=case_data["moderator"], inline=True)
        embed.add_field(name="Tarih (UTC)", value=case_data["time"], inline=False)
        embed.add_field(name="Sebep", value=f"```{case_data['reason']}```", inline=False)
        if "extra" in case_data:
            for k, v in case_data["extra"].items():
                embed.add_field(name=k, value=str(v), inline=True)
        await ctx.respond(embed=embed)

    @commands.slash_command(name="setlogchannel", description="Moderasyon log kanalını ayarlar.")
    @commands.has_permissions(manage_guild=True)
    async def set_log_channel(self, ctx, channel: Option(discord.TextChannel, "Moderasyon loglarının gönderileceği kanal", required=False) = None):
        target_channel = channel or ctx.channel
        db = Database.load()
        db["log_channel"] = target_channel.id
        Database.save(db)
        await ctx.respond(f"✅ Moderasyon logları artık {target_channel.mention} kanalına gönderilecek.")

    @commands.slash_command(name="clearmodlog", description="Moderasyon log kanalı yapılandırmasını sıfırlar.")
    @commands.has_permissions(manage_guild=True)
    async def clear_log_channel(self, ctx):
        db = Database.load()
        db["log_channel"] = None
        Database.save(db)
        await ctx.respond("✅ Moderasyon log kanalı sıfırlandı. (mod-logs yedeği aktif)")
    # ==========================================
    # 4. LISTENERS & AUTOMOD
    # ==========================================
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return

        db = Database.load()
        am = db.get("automod", {})
        if not am.get("enabled", True):
            return

        # Yöneticiler AutoMod'dan etkilenmez
        if message.author.guild_permissions.administrator:
            return

        # Muafiyet Kontrolü (Kanal veya Rol)
        if message.channel.id in db.get("bypass_channels", []):
            return

        user_roles = [r.id for r in message.author.roles]
        if any(role_id in db.get("bypass_roles", []) for role_id in user_roles):
            return

        content_lower = message.content.lower()
        save_needed = False

        # 1. LINK FILTER (If enabled and message contains Discord invite link)
        if am.get("delete_links", False) and re.search(r'\bdiscord\.gg/[a-zA-Z0-9]+\b', content_lower):
            try:
                await message.delete()
                await message.channel.send(f"⚠️ {message.author.mention}, Discord davet linkleri bu sunucuda yasaktır!", delete_after=5)
                await self.log(message.guild, "DISCORD INVITE", message.author, "SİSTEM", f"Davet Linki Silindi: {message.content}")
            except discord.Forbidden:
                pass
            return

        # 2. BADWORD FILTER (Regex based word boundary)
        badwords = db.get("badwords", [])
        if badwords:
            pattern = re.compile(r'\b(?:' + '|'.join(map(re.escape, badwords)) + r')\b', re.IGNORECASE)
            if pattern.search(content_lower):
                try:
                    await message.delete()
                    await message.channel.send(f"🤬 {message.author.mention}, lütfen küfürlü konuşmayın!", delete_after=5)
                    await self.log(message.guild, "BAD WORD", message.author, "SİSTEM", f"Sansürlenen Mesaj: {message.content}")
                except discord.Forbidden:
                    pass
                return

        # 3. SPAM FILTER
        if am.get("anti_spam", True):
            uid = str(message.author.id)
            now = datetime.datetime.utcnow().timestamp()
            db.setdefault("spam_cache", {})
            spam_list = db["spam_cache"].setdefault(uid, [])
            spam_list.append(now)
            db["spam_cache"][uid] = [t for t in spam_list if now - t < 5]
            save_needed = True

            if len(db["spam_cache"][uid]) >= 5:
                try:
                    await message.delete()
                    if hasattr(message.author, "timeout_for"):
                        await message.author.timeout_for(datetime.timedelta(minutes=5), reason="AutoMod: Hızlı Mesaj Gönderimi (Spam)")
                    elif hasattr(message.author, "timeout"):
                        await message.author.timeout(datetime.timedelta(minutes=5), reason="AutoMod: Hızlı Mesaj Gönderimi (Spam)")
                    else:
                        raise AttributeError("Member timeout API not found")
                    await message.channel.send(f"🛑 {message.author.mention} spam yaptığı için 5 dakika susturuldu.")
                    await self.log(message.guild, "ANTI-SPAM", message.author, "SİSTEM", "Spam tespit edildi", {"Süre": "5 dakika"})
                    db["spam_cache"][uid] = []
                    save_needed = True
                except (discord.Forbidden, AttributeError):
                    pass

        if save_needed:
            Database.save(db)
    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or not before.guild: return
        if before.content == after.content: return
        # Düzenleme yoluyla AutoMod'u atlatmayı engellemek için tekrar kontrol et
        await self.on_message(after)
        # Loglama
        db = Database.load()
        log_channel_id = db.get("log_channel")
        if log_channel_id:
            channel = before.guild.get_channel(log_channel_id)
            if channel:
                embed = discord.Embed(title="Mesaj Düzenlendi", color=discord.Color.blue(), url=after.jump_url)
                embed.add_field(name="Kullanıcı", value=before.author.mention, inline=False)
                embed.add_field(name="Önceki", value=before.content[:1024] or "Boş", inline=False)
                embed.add_field(name="Sonraki", value=after.content[:1024] or "Boş", inline=False)
                embed.set_footer(text=f"Kanal: #{before.channel.name}")
                await channel.send(embed=embed)
    @commands.Cog.listener()
    async def on_member_join(self, member):
        db = Database.load()
        am = db.get("automod", {})
        if not am.get("anti_raid", True):
            return
        now = datetime.datetime.utcnow().timestamp()
        gid = str(member.guild.id)
        db.setdefault("raid_cache", {})
        db["raid_cache"].setdefault(gid, []).append(now)
       
        # Son 10 saniyedeki katılımları say
        db["raid_cache"][gid] = [t for t in db["raid_cache"][gid] if now - t < 10]
        # 10 saniyede 6'dan fazla katılım = BASKIN modu
        if len(db["raid_cache"][gid]) > 6:
            # Sunucuyu kilitle (doğrulama seviyesini en yükseğe ayarla)
            try:
                await member.guild.edit(verification_level=discord.VerificationLevel.highest, reason="AutoMod Anti-Baskın Tetiklendi")
                if member.guild.system_channel:
                    await member.guild.system_channel.send("**BASIN TESPİT EDİLDİ!** Sunucu doğrulama seviyesi geçici olarak en yükseğe ayarlandı.")
            except discord.Forbidden:
                pass
           
            await self.log(member.guild, "ANTI-RAID", "SUNUCU", "SİSTEM", "Bot saldırısı / Baskın tespit edildi.")
        Database.save(db)
    # ---------------- HATA YAKALAYICI ---------------- #
    @commands.Cog.listener()
    async def on_application_command_error(self, ctx: discord.ApplicationContext, error: discord.DiscordException):
        if isinstance(error, commands.CheckFailure):
            return  # Bot seviyesinde zaten ele alındı
        if isinstance(error, commands.MissingPermissions):
            await ctx.respond(f"❌ Bu komutu kullanmak için gerekli yetkilere sahip değilsiniz.\nEksik Yetkiler: `{', '.join(error.missing_permissions)}`", ephemeral=True)
        elif isinstance(error, commands.BotMissingPermissions):
            await ctx.respond(f"❌ Bu işlemi yapmak için şu yetkilere ihtiyacım var: `{', '.join(error.missing_permissions)}`", ephemeral=True)
        else:
            # Beklenmeyen hatalar
            print(f"Bilinmeyen Hata: {error}")
            try:
                await ctx.respond(f"❌ Bir hata oluştu: `{error}`", ephemeral=True)
            except discord.NotFound:
                pass
def setup(bot):
    bot.add_cog(Moderation(bot))