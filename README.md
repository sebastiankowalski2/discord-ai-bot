# Discord AI Bot

Bot w Pythonie (`discord.py`) z komendami slash, pamięcią SQLite per użytkownik + kanał i bezpiecznym zachowaniem przy limitach API.

## Zasada kosztów

Bot nie ma płatnego fallbacku, nie kupuje kredytów i nie wykonuje upgrade'u. Przy HTTP 429 robi przerwę dla danego providera, a następnie próbuje kolejnego skonfigurowanego endpointu. Gdy wszystkie opcje są niedostępne, informuje użytkownika i kończy próbę. Nie ma gwarancji, że zewnętrzny dostawca utrzyma darmowy plan lub jego limity.

## Funkcje

- `/ask` — rozmowa z pamięcią oddzieloną per użytkownik i kanał.
- `/reset` — usuwa pamięć bieżącego użytkownika na bieżącym kanale.
- `/forgetme` — usuwa wszystkie wiadomości przypisane do użytkownika.
- `/status`, `/model`, `/help`.
- Lokalny limit zapytań, obsługa HTTP 429 i limitu długości wiadomości Discord.
- SQLite, trwała pamięć po restarcie.
- Groq jako domyślny provider; opcjonalny drugi endpoint zgodny z OpenAI Chat Completions.

## Instalacja

Wymagany Python 3.11+.

1. W Discord Developer Portal utwórz aplikację i bota.
2. Skopiuj token bota.
3. W OAuth2 -> URL Generator zaznacz `bot` oraz `applications.commands`, dodaj bota na serwer z uprawnieniami `Send Messages` i `Use Slash Commands`.
4. Nie trzeba włączać Message Content Intent — bot działa przez slash commands.
5. Zainstaluj zależności:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
```

6. Uzupełnij `.env`: `DISCORD_TOKEN` i `GROQ_API_KEY`. Klucz Groq: https://console.groq.com/keys
7. Uruchom: `python -m bot.main`

Nazwy modeli i ich dostępność mogą się zmieniać. Zweryfikuj aktualną listę modeli i limity w panelu/dokumentacji Groq. Domyślna lista modeli jest konfigurowalna przez `GROQ_MODELS`.

## Fallback

Można ustawić drugi endpoint kompatybilny z OpenAI:

```env
FALLBACK_API_BASE=https://adres-dostawcy/v1
FALLBACK_API_KEY=...
FALLBACK_MODELS=model-1,model-2
```

Pozostaw te pola puste, jeśli nie masz drugiego dostawcy. Nie zakładaj, że limity różnych modeli jednego dostawcy są niezależne. Używaj wyłącznie endpointu, którego darmowy plan, limity, dostępność w Polsce/EOG i warunki użycia zostały przez Ciebie sprawdzone.

## Konfiguracja

- `DISCORD_GUILD_ID` — ID serwera; przyspiesza synchronizację komend.
- `ALLOWED_CHANNEL_ID` — opcjonalne ograniczenie bota do jednego kanału.
- `DATABASE_PATH` — lokalizacja SQLite.
- `MAX_HISTORY_MESSAGES` — liczba wiadomości kontekstu.
- `MAX_OUTPUT_TOKENS` — limit odpowiedzi wysyłany do API.
- `USER_REQUESTS_PER_MINUTE` — lokalny limit na użytkownika.

## Prywatność

Historia jest wysyłana do dostawcy AI jako kontekst. `/reset` usuwa historię bieżącego kanału dla danego użytkownika, `/forgetme` usuwa wszystkie jego rekordy. Nie skonfigurowano backupów. Jeśli dodasz kopie zapasowe, musisz też uwzględnić usuwanie z nich danych. Nie udostępniaj pliku `.env`; klucze trzymaj poza repozytorium.

## Hosting 24/7

Projekt wymaga hostingu, który pozwala na stały proces Pythona i trwały dysk. Darmowe platformy mogą usypiać proces, wymagać karty, ograniczać transfer, naliczać opłaty za dodatki albo odzyskiwać nieaktywne zasoby. Nie da się uczciwie zagwarantować darmowego, niezawodnego hostingu 24/7. Przed wdrożeniem sprawdź warunki i ryzyko opłat. Nie obchodź usypiania sztucznym pingowaniem.

## Test lokalny

```bash
python -m compileall bot
```

Kod nie był testowany na Twoim koncie Discord ani na prawdziwych kluczach API. Najpierw uruchom go na prywatnym serwerze Discord. Sprawdź aktualne warunki dostawców API i hostingu przed wdrożeniem.

## Aktualizacje

Uruchamiaj jako zwykły użytkownik, nie root. Nie używaj automatycznego skryptu pobierającego kod z GitHuba i uruchamiającego go jako root. Przed aktualizacją sprawdź zmiany i zrób kopię bazy danych.
