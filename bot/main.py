import asyncio
import logging
import time
from collections import defaultdict, deque

import discord
from discord import app_commands
from discord.ext import commands

from bot.config import Config
from bot.providers import Provider, ProviderError
from bot.storage import Storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("discord-ai-bot")
SYSTEM = ("Jesteś pomocnym asystentem na Discordzie. Odpowiadaj naturalnie po polsku, "
          "chyba że użytkownik pisze w innym języku. Bądź konkretny i nie udawaj dostępu "
          "do internetu ani narzędzi, których nie masz.")

def split_text(text, limit=1900):
    out = []
    text = text.strip()
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        out.append(text)
    return out or ["(pusta odpowiedź)"]

class Bot(commands.Bot):
    def __init__(self, cfg):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)
        self.cfg = cfg
        self.db = Storage(cfg.db_path)
        self.providers = []
        if cfg.groq_key:
            self.providers.append(Provider("Groq", "https://api.groq.com/openai/v1",
                                           cfg.groq_key, cfg.groq_models, cfg.max_tokens))
        if cfg.fallback_url and cfg.fallback_key and cfg.fallback_models:
            self.providers.append(Provider("Fallback", cfg.fallback_url, cfg.fallback_key,
                                           cfg.fallback_models, cfg.max_tokens))
        self.active_provider = "brak"
        self.active_model = "brak"
        self.announced_model = None
        self.limits = defaultdict(deque)
        self.locks = defaultdict(asyncio.Lock)

    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return

        if not self.cfg.channel_id:
            return

        if message.channel.id != self.cfg.channel_id:
            return

        prompt = message.content.strip()
        if not prompt:
            return

        if self.limited_by_local_rpm(message.author.id):
            return

        key = (message.author.id, message.channel.id)

        async with self.locks[key]:
            history = await self.db.history(
                message.author.id,
                message.channel.id,
                self.cfg.history
            )

            try:
                async with message.channel.typing():
                    answer = await self.generate(history, prompt)

                await self.db.add(
                    message.author.id, message.channel.id, "user", prompt
                )
                await self.db.add(
                    message.author.id, message.channel.id, "assistant", answer
                )

                for chunk in split_text(answer):
                    await message.channel.send(
                        chunk,
                        reference=message if chunk == split_text(answer)[0] else None
                    )

            except ProviderError as e:
                await message.channel.send(f"⚠️ {e}", reference=message)

    async def setup_hook(self):
        await self.db.init()
        if self.cfg.guild_id:
            guild = discord.Object(id=self.cfg.guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self):
        log.info("Zalogowano jako %s", self.user)
        await self.change_presence(activity=discord.Game(name="/ask — AI"))

    def limited_by_local_rpm(self, uid):
        q = self.limits[uid]
        now = time.monotonic()
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.cfg.rpm:
            return True
        q.append(now)
        return False

    async def generate(self, history, prompt):
        if not self.providers:
            raise ProviderError("Brak dostawcy AI. Uzupełnij GROQ_API_KEY w .env.")
        msgs = [{"role": "system", "content": SYSTEM}, *history, {"role": "user", "content": prompt}]
        errors, waits = [], []
        for p in self.providers:
            if p.cooling():
                waits.append(max(1, int(p.cooldown_until-time.time())))
                continue
            for model in p.models:
                try:
                    answer = await p.ask(model, msgs)
                    self.active_provider, self.active_model = p.name, model
                    return answer
                except ProviderError as e:
                    errors.append(str(e))
                    if e.limited:
                        waits.append(e.retry_after)
                        break
        wait = min(waits) if waits else 300
        detail = " | ".join(errors[:2])
        raise ProviderError(f"Wszystkie skonfigurowane API są niedostępne. Spróbuj za ok. {max(1, wait//60)} min. {detail}")

    async def handle_ask(self, interaction, prompt):
        if self.cfg.channel_id and interaction.channel_id != self.cfg.channel_id:
            await interaction.response.send_message(f"Używaj mnie na kanale <#{self.cfg.channel_id}>.", ephemeral=True)
            return
        if self.limited_by_local_rpm(interaction.user.id):
            await interaction.response.send_message("Limit zapytań: odczekaj chwilę.", ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        cid = interaction.channel_id or 0
        async with self.locks[(interaction.user.id, cid)]:
            history = await self.db.history(interaction.user.id, cid, self.cfg.history)
            try:
                async with interaction.channel.typing():
                    answer = await self.generate(history, prompt)
                selected = (self.active_provider, self.active_model)
                if self.announced_model != selected:
                    await interaction.followup.send(
                        f"ℹ️ Aktualnie używam modelu **{self.active_model}** ({self.active_provider})."
                    )
                    self.announced_model = selected
                await self.db.add(interaction.user.id, cid, "user", prompt)
                await self.db.add(interaction.user.id, cid, "assistant", answer)
                chunks = split_text(answer)
                await interaction.followup.send(chunks[0])
                for chunk in chunks[1:]:
                    await interaction.channel.send(chunk)
            except ProviderError as e:
                await interaction.followup.send(f"⚠️ {e}")
            except Exception:
                log.exception("Błąd obsługi /ask")
                await interaction.followup.send("Wystąpił błąd. Spróbuj ponownie później.")

def main():
    cfg = Config.load()
    bot = Bot(cfg)

    @bot.tree.command(name="ask", description="Zadaj pytanie asystentowi AI")
    @app_commands.describe(prompt="Wiadomość do asystenta")
    async def ask(interaction: discord.Interaction, prompt: str):
        await bot.handle_ask(interaction, prompt)

    @bot.tree.command(name="reset", description="Wyczyść pamięć rozmowy na tym kanale")
    async def reset(interaction: discord.Interaction):
        n = await bot.db.reset(interaction.user.id, interaction.channel_id or 0)
        await interaction.response.send_message(f"Usunięto {n} wiadomości z tej rozmowy.", ephemeral=True)

    @bot.tree.command(name="forgetme", description="Usuń wszystkie zapisane rozmowy przypisane do Ciebie")
    async def forgetme(interaction: discord.Interaction):
        n = await bot.db.forget(interaction.user.id)
        await interaction.response.send_message(f"Usunięto {n} zapisanych wiadomości.", ephemeral=True)

    @bot.tree.command(name="status", description="Pokaż stan providerów AI")
    async def status(interaction: discord.Interaction):
        lines = []
        for p in bot.providers:
            state = f"limit/przerwa ({max(0,int(p.cooldown_until-time.time()))} s)" if p.cooling() else "gotowy"
            lines.append(f"• {p.name}: {', '.join(p.models)} — {state}")
        await interaction.response.send_message(
            ("\n".join(lines) or "Brak skonfigurowanych providerów.") +
            f"\nOstatni model: {bot.active_model} ({bot.active_provider})", ephemeral=True)

    @bot.tree.command(name="model", description="Pokaż ostatnio użyty model")
    async def model(interaction: discord.Interaction):
        await interaction.response.send_message(
            f"Ostatnio użyty: {bot.active_model} ({bot.active_provider}).", ephemeral=True)

    @bot.tree.command(name="help", description="Pokaż pomoc")
    async def help_cmd(interaction: discord.Interaction):
        await interaction.response.send_message(
            "**Komendy:** `/ask` rozmowa, `/reset` wyczyść pamięć na kanale, "
            "`/forgetme` usuń wszystkie swoje dane, `/status` stan API, `/model` ostatni model.\n"
            "Pamięć jest osobna dla użytkownika i kanału. Bot nie przełącza się na płatne API.",
            ephemeral=True)

    bot.run(cfg.token)

if __name__ == "__main__":
    main()
