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
def system_prompt(internet_enabled):
    base = (
        "Jesteś pomocnym asystentem na Discordzie. Odpowiadaj naturalnie po polsku, "
        "chyba że użytkownik pisze w innym języku. Bądź konkretny. "
    )
    if internet_enabled:
        return base + (
            "Wyszukiwanie w internecie jest włączone. Użyj go, gdy pytanie wymaga "
            "aktualnych informacji, źródeł lub faktów, których możesz nie znać. "
            "Nie twierdź, że szukałeś, jeśli narzędzie nie zostało użyte. "
            "Jeśli wyszukiwanie się nie powiedzie, jasno powiedz, że nie udało się "
            "zweryfikować aktualnych informacji; nie wymyślaj wyników ani źródeł."
        )
    return base + (
        "Wyszukiwanie w internecie jest WYŁĄCZONE i nie masz dostępu do aktualnego "
        "wyszukiwania. Jeśli użytkownik pyta o informacje bieżące lub zależne od daty "
        "(np. dzisiejsze mecze, aktualne wyniki, pogodę, kursy, wiadomości, godziny "
        "otwarcia), powiedz wprost, że wyszukiwanie jest wyłączone. Poinformuj, że "
        "administrator może je włączyć komendą /internet enabled:true. Nie zgaduj "
        "ani nie przedstawiaj nieaktualnej wiedzy jako aktualnej. Możesz zaoferować "
        "ogólną wiedzę, wyraźnie zaznaczając, że nie została sprawdzona na żywo."
    )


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
        self.started_at = time.monotonic()
        self.error_logs = deque(maxlen=50)
        self.stats = {"requests": 0, "searches": 0, "prompt_tokens": 0,
                      "completion_tokens": 0, "total_tokens": 0, "api_errors": 0}

    async def internet_enabled(self, guild_id):
        return (await self.db.get_setting(f"internet:{guild_id}", "0")) == "1"

    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None or message.content.startswith("!"):
            return
        if not self.cfg.channel_id or message.channel.id != self.cfg.channel_id:
            return
        prompt = message.content.strip()
        if not prompt:
            return
        if self.limited_by_local_rpm(message.author.id):
            return
        key = (message.author.id, message.channel.id)
        async with self.locks[key]:
            history = await self.db.history(message.author.id, message.channel.id, self.cfg.history)
            try:
                async with message.channel.typing():
                    answer = await self.generate(
                        history, prompt, await self.internet_enabled(message.guild.id)
                    )
                await self.db.add(message.author.id, message.channel.id, "user", prompt)
                await self.db.add(message.author.id, message.channel.id, "assistant", answer)
                chunks = split_text(answer)
                for index, chunk in enumerate(chunks):
                    await message.channel.send(chunk, reference=message if index == 0 else None)
            except ProviderError as e:
                await message.channel.send(f"⚠️ {e.user_message}", reference=message)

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

    async def generate(self, history, prompt, browser_search=False):
        self.stats["requests"] += 1
        if not self.providers:
            raise ProviderError("Brak dostawcy AI. Uzupełnij GROQ_API_KEY w .env.")
        msgs = [{"role": "system", "content": system_prompt(browser_search)},
                *history, {"role": "user", "content": prompt}]
        errors, waits = [], []
        for p in self.providers:
            if p.cooling():
                waits.append(max(1, int(p.cooldown_until-time.time())))
                continue
            for model in p.models:
                try:
                    answer, usage, searched = await p.ask(
                        model, msgs, browser_search=browser_search
                    )
                    self.active_provider, self.active_model = p.name, model
                    self.stats["prompt_tokens"] += usage["prompt"]
                    self.stats["completion_tokens"] += usage["completion"]
                    self.stats["total_tokens"] += usage["total"]
                    if searched:
                        self.stats["searches"] += searched
                    return answer
                except ProviderError as e:
                    self.stats["api_errors"] += 1
                    if browser_search and p.name == "Groq":
                        self.stats["internet_api_errors"] += 1
                    self.error_logs.append(
                        f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())} UTC | "
                        f"{p.name} | {e.diagnostic}"
                    )
                    errors.append(e)
                    if e.limited:
                        waits.append(e.retry_after)
                        break
        wait = min(waits) if waits else 300
        retry = f" Spróbuj ponownie za około {max(1, wait//60)} min." if waits else " Spróbuj ponownie później."
        if any(e.code == "context_length_exceeded" for e in errors):
            user_message = (
                "Ta rozmowa zawiera już za dużo wcześniejszych wiadomości, żeby model mógł ją przetworzyć. "
                "Użyj /reset, aby rozpocząć czystą rozmowę, albo wyślij krótszą wiadomość."
            )
        elif any(e.code == "rate_limit_exceeded" or e.limited for e in errors):
            user_message = "Usługa AI osiągnęła chwilowy limit zapytań." + retry
        elif errors:
            user_message = "Nie udało mi się teraz uzyskać odpowiedzi od usługi AI. Spróbuj ponownie później."
        else:
            user_message = "Wszyscy dostawcy AI są chwilowo zajęci lub niedostępni." + retry
        diagnostics = " | ".join(e.diagnostic for e in errors[:3]) or "Brak szczegółów; dostawcy są w okresie przerwy."
        raise ProviderError(user_message, user_message=user_message, diagnostic=diagnostics,
                            code=errors[0].code if errors else None)

    async def handle_ask(self, interaction, prompt):
        if self.cfg.channel_id and interaction.channel_id != self.cfg.channel_id:
            await interaction.response.send_message(
                f"Używaj mnie na kanale <#{self.cfg.channel_id}>.", ephemeral=True
            )
            return
        if self.limited_by_local_rpm(interaction.user.id):
            await interaction.response.send_message(
                "Limit zapytań: odczekaj chwilę.", ephemeral=True
            )
            return
        await interaction.response.defer(thinking=True)
        cid = interaction.channel_id or 0
        async with self.locks[(interaction.user.id, cid)]:
            history = await self.db.history(interaction.user.id, cid, self.cfg.history)
            try:
                internet = bool(interaction.guild and await self.internet_enabled(interaction.guild.id))
                async with interaction.channel.typing():
                    answer = await self.generate(history, prompt, internet)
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
                await interaction.followup.send(f"⚠️ {e.user_message}")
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
        await interaction.response.send_message(
            f"Usunięto {n} wiadomości z tej rozmowy.", ephemeral=True
        )

    @bot.tree.command(name="forgetme", description="Usuń wszystkie zapisane rozmowy przypisane do Ciebie")
    async def forgetme(interaction: discord.Interaction):
        n = await bot.db.forget(interaction.user.id)
        await interaction.response.send_message(
            f"Usunięto {n} zapisanych wiadomości.", ephemeral=True
        )

    @bot.tree.command(name="internet", description="Włącz lub wyłącz wyszukiwanie w internecie")
    @app_commands.describe(enabled="Włącz (tak) lub wyłącz (nie); pomiń, aby sprawdzić status")
    async def internet(interaction: discord.Interaction, enabled: bool | None = None):
        if interaction.guild is None:
            await interaction.response.send_message("Ta komenda działa tylko na serwerze.", ephemeral=True)
            return
        if not interaction.permissions.manage_guild:
            await interaction.response.send_message(
                "Tylko administrator z uprawnieniem Zarządzanie serwerem może zmienić to ustawienie.",
                ephemeral=True,
            )
            return
        key = f"internet:{interaction.guild.id}"
        if enabled is None:
            current = await bot.internet_enabled(interaction.guild.id)
        else:
            await bot.db.set_setting(key, "1" if enabled else "0")
            current = enabled
        status_text = "włączone" if current else "wyłączone"
        await interaction.response.send_message(
            f"Wyszukiwanie w internecie jest **{status_text}**. "
            "Ustawienie jest zapisywane w SQLite.",
            ephemeral=True,
        )

    @bot.tree.command(name="status", description="Pokaż stan bota i API")
    async def status(interaction: discord.Interaction):
        internet = bool(interaction.guild and await bot.internet_enabled(interaction.guild.id))
        lines = [
            f"**Model:** {bot.active_model} ({bot.active_provider})",
            f"**Internet:** {'włączony' if internet else 'wyłączony'}",
            f"**Zapytania od uruchomienia:** {bot.stats['requests']}",
            f"**Użycia Browser Search:** {bot.stats['searches']}",
        ]
        if interaction.permissions.manage_guild:
            provider_lines = []
            for p in bot.providers:
                state = (f"przerwa ({max(0, int(p.cooldown_until-time.time()))} s)"
                         if p.cooling() else "gotowy")
                provider_lines.append(f"• {p.name}: {', '.join(p.models)} — {state}")
            try:
                message_count = await bot.db.message_count()
                db_state = "OK"
            except Exception:
                message_count, db_state = "błąd", "niedostępna"
            uptime = int(time.monotonic() - bot.started_at)
            lines += [
                "", "**Diagnostyka administratora**",
                f"**Dostawcy:**\n{chr(10).join(provider_lines) or 'brak'}",
                f"**Tokeny (API usage):** {bot.stats['total_tokens']} "
                f"(wejście {bot.stats['prompt_tokens']} / wyjście {bot.stats['completion_tokens']})",
                f"**Błędy API łącznie:** {bot.stats['api_errors']}",
                f"**Lokalny limit:** {bot.cfg.rpm} zapytań/min/użytkownik",
                f"**Długość historii:** {bot.cfg.history} wiadomości",
                f"**Wiadomości w SQLite:** {message_count}; DB: {db_state}",
                f"**Uptime:** {uptime // 3600}h {(uptime % 3600) // 60}m",
                f"**Discord:** {'połączony' if bot.is_ready() else 'brak połączenia'}",
            ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @bot.tree.command(name="logs", description="Pokaż ostatnie błędy techniczne (administrator)")
    async def logs(interaction: discord.Interaction):
        if not interaction.permissions.manage_guild:
            await interaction.response.send_message(
                "Ta komenda jest dostępna tylko dla administratorów z uprawnieniem Zarządzanie serwerem.",
                ephemeral=True,
            )
            return
        recent = list(bot.error_logs)[-10:]
        if not recent:
            content = "Brak zapisanych błędów od ostatniego uruchomienia bota."
        else:
            content = "**Ostatnie błędy (czas UTC):**\n```text\n" + "\n".join(recent) + "\n```"
            if len(content) > 1900:
                content = content[-1890:]
        await interaction.response.send_message(content, ephemeral=True)

    @bot.tree.command(name="model", description="Pokaż ostatnio użyty model")
    async def model(interaction: discord.Interaction):
        await interaction.response.send_message(
            f"Ostatnio użyty: {bot.active_model} ({bot.active_provider}).", ephemeral=True
        )

    @bot.tree.command(name="help", description="Pokaż pomoc")
    async def help_cmd(interaction: discord.Interaction):
        await interaction.response.send_message(
            "**Komendy:** `/ask` rozmowa, `/reset` wyczyść pamięć na kanale, "
            "`/forgetme` usuń wszystkie swoje dane, `/internet` zarządzanie wyszukiwaniem "
            "(administrator), `/status` diagnostyka, `/logs` ostatnie błędy (administrator), `/model` ostatni model.\n"
            "Pamięć jest osobna dla użytkownika i kanału. Bot nie przełącza się na płatne API. "
            "Wyszukiwanie jest domyślnie wyłączone.",
            ephemeral=True,
        )

    bot.run(cfg.token)


if __name__ == "__main__":
    main()
