import discord
from discord.ext import commands
import psutil
import platform
import time
import os
import subprocess
import asyncio
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()
ADMIN_ROLE_ID = int(os.getenv("ADMIN_ROLE"))

class SystemStats(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.start_time = time.time()

    def get_dxdiag_info(self):
        """Fetch dxdiag data on Windows systems."""
        if platform.system() != "Windows":
            uname = platform.uname()
            return f"{uname.system} {uname.release} (Non-Windows)"

        try:
            # Run DxDiag silently and save to a file
            temp_file = "dxdiag_output.txt"
            subprocess.run(f"dxdiag /t {temp_file}", shell=True, check=True)
            
            # Read the file and extract the needed lines
            os_name = "Unknown OS"
            processor = "Unknown CPU"
            
            if os.path.exists(temp_file):
                with open(temp_file, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
                    for line in lines:
                        if "Operating System:" in line:
                            os_name = line.split(":")[1].strip()
                        if "Processor:" in line:
                            processor = line.split(":")[1].strip()
                
                os.remove(temp_file) # Clean up temp file
                return f"{os_name}\nCPU Model: {processor}"
        except Exception as e:
            return f"Error fetching DxDiag: {str(e)}"

    def create_bar(self, percentage, length=15):
        filled_len = int(length * percentage / 100)
        bar = '█' * filled_len + '░' * (length - filled_len)
        return f"|{bar}| {percentage}%"

    @discord.slash_command(name="system", description="Sadece yetkili: Sistem durumunu kontrol et")
    @commands.has_role(ADMIN_ROLE_ID)
    async def system_info(self, ctx: discord.ApplicationContext):
        # Use defer since DxDiag and CPU measurement take time
        await ctx.defer() 
        
        # Get DxDiag info (running in a separate thread would be better to avoid blocking, but keeping it simple)
        os_info = self.get_dxdiag_info()
        
        cpu_usage = psutil.cpu_percent(interval=0.5)
        cpu_bar = self.create_bar(cpu_usage)
        
        ram = psutil.virtual_memory()
        ram_bar = self.create_bar(ram.percent)
        
        uptime_seconds = int(time.time() - self.start_time)
        uptime_str = str(timedelta(seconds=uptime_seconds))

        embed = discord.Embed(
            title="🖥️ Sistem Monitörü",
            color=discord.Color.red(),
            description="Yetkili personel için sunucu ortamı detayları."
        )

        embed.add_field(name="🌐 İşletim Sistemi & Donanım", value=f"```\n{os_info}```", inline=False)
        embed.add_field(name="🧠 CPU Yükü", value=f"```\n{cpu_bar}```", inline=True)
        embed.add_field(name="💾 RAM Kullanımı", value=f"```\n{ram_bar}```", inline=True)
        embed.add_field(name="⏱️ Çalışma Süresi", value=f"```\n{uptime_str}```", inline=True)

        embed.set_footer(text=f"Yetkili: {ctx.author}", icon_url=ctx.author.display_avatar.url)
        
        await ctx.followup.send(embed=embed)

    @system_info.error
    async def system_info_error(self, ctx: discord.ApplicationContext, error):
        if isinstance(error, commands.MissingRole):
            await ctx.respond("❌ Bu komutu kullanmaya yetkiniz yok.", ephemeral=True)
        else:
            await ctx.respond(f"⚠️ Bir hata oluştu: {str(error)}", ephemeral=True)

def setup(bot):
    bot.add_cog(SystemStats(bot))