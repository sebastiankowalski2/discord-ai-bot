# Discord AI Bot

Bot w Pythonie (`discord.py`) z automatycznym odpowiadaniem na wybranym kanale, komendami slash, pamięcią SQLite per użytkownik + kanał i opcjonalnym wyszukiwaniem Groq Browser Search.

## Zasada kosztów

Bot nie ma płatnego fallbacku, nie kupuje kredytów i nie wykonuje upgrade'u. Przy HTTP 429 robi przerwę dla danego providera, a następnie próbuje kolejnego skonfigurowanego endpointu. Gdy wszystkie opcje są niedostępne, informuje użytkownika i kończy próbę. Nie ma gwarancji, że zewnętrzny dostawca utrzyma darmowy plan lub jego limity.

Wyszukiwanie internetowe jest **domyślnie wyłączone** i włącza je administrator komendą `/internet enabled:true`. Groq Browser Search może mieć odrębne warunki, limity lub rozliczenia — przed włączeniem sprawdź aktualny Usage/Billing w Groq Console. Sama dostępność darmowego planu modelu nie oznacza, że wyszukiwanie jest bezpłatne.

## Funkcje

- Automatyczne odpowiedzi na zwykłe wiadomości na kanale wskazanym przez `ALLOWED_CHANNEL_ID`.
- `/ask` — rozmowa z pamięcią oddzieloną per użytkownik i kanał.
- `/reset` — usuwa pamięć bieżącego użytkownika na bieżącym kanale.
- `/forgetme` — usuwa wszystkie wiadomości przypisane do użytkownika.
- `/internet` — pokazuje stan; `/internet enabled:true` włącza, `/internet enabled:false` wyłącza (tylko osoby z uprawnieniem Manage Server). Ustawienie jest zapisywane w SQLite per serwer i domyślnie wyłączone.
- `/status` — status i statystyki, `/logs` — ostatnie błędy techniczne (tylko administrator), `/model`, `/help`.
- Groq Browser Search dostępne dla modeli GPT-OSS 20B/120B; model sam decyduje, czy skorzystać z narzędzia (`tool_choice:auto`). Gdy wyłączone, żadne narzędzie wyszukiwania nie jest przekazywane do API, a instrukcja systemowa nakazuje botowi jasno informować o braku dostępu do aktualnych danych (z podpowiedzią `/internet enabled:true`) zamiast zgadywać. Gdy wyszukiwanie jest włączone, bot ma jasno zgłosić niepowodzenie weryfikacji i nie wymyślać aktualnych informacji.
- Lokalny limit zapytań, obsługa HTTP 429 i limitu długości wiadomości Discord.
- SQLite, trwała pamięć i ustawienia po restarcie.
- Groq jako domyślny provider; opcjonalny drugi endpoint zgodny z OpenAI Chat Completions. Brak płatnego fallbacku skonfigurowanego automatycznie.

## Instalacja

Wymagany Python 3.11+.

1. W Discord Developer Portal utwórz aplikację i bota.
2. Skopiuj token bota.
3. W OAuth2 -> URL Generator zaznacz `bot` oraz `applications.commands`, dodaj bota na serwer z uprawnieniami `Send Messages` i `Use Slash Commands`.
4. Włącz **Message Content Intent** w zakładce Bot w Developer Portal, ponieważ automatyczne odpowiedzi odczytują treść wiadomości. W kodzie intent jest również aktywowany.
5. Zainstaluj zależności:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
```

6. Uzupełnij `.env`: `DISCORD_TOKEN` i `GROQ_API_KEY`. Klucz Groq: https://console.groq.com/keys
7. Ustaw `ALLOWED_CHANNEL_ID` na ID kanału, na którym bot ma odpowiadać.
8. Uruchom: `python -m bot.main`

Nazwy modeli i ich dostępność mogą się zmieniać. Zweryfikuj aktualną listę modeli i limity w panelu/dokumentacji Groq. Domyślna lista modeli jest konfigurowalna przez `GROQ_MODELS`.

## Wyszukiwanie w internecie

Groq Browser Search jest wbudowanym narzędziem po stronie Groq i obecnie obsługuje m.in. `openai/gpt-oss-20b` oraz `openai/gpt-oss-120b`. Bot przekazuje narzędzie wyłącznie po włączeniu ustawienia `/internet`; `tool_choice:auto` pozwala modelowi zdecydować, czy wyszukiwanie jest potrzebne. Nie oznacza to, że każda odpowiedź wykona wyszukiwanie.

Liczba tokenów zależy od długości historii, pytania, odpowiedzi i materiałów zwróconych przez wyszukiwanie. Bot sumuje pola `usage` zwracane przez API, jeśli są dostępne. Licznik wykonań wyszukiwania jest raportowany oddzielnie i opiera się na metadanych narzędzi w odpowiedzi API; jeśli dostawca nie zwróci informacji o narzędziu, licznik może nie odzwierciedlać wszystkich wykonań. Sprawdź również rozliczenia w Groq Console.

Dokumentacja: https://console.groq.com/docs/tool-use/built-in-tools/browser-search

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
- `ALLOWED_CHANNEL_ID` — kanał automatycznych odpowiedzi i opcjonalne ograniczenie `/ask`.
- `DATABASE_PATH` — lokalizacja SQLite.
- `MAX_HISTORY_MESSAGES` — liczba wiadomości kontekstu.
- `MAX_OUTPUT_TOKENS` — limit odpowiedzi wysyłany do API.
- `USER_REQUESTS_PER_MINUTE` — lokalny limit na użytkownika.

## Status i diagnostyka

`/status` pokazuje m.in. liczbę faktycznych użyć Browser Search raportowaną w metadanych odpowiedzi API. Licznik zlicza wykonania narzędzia, a nie zapytania wysłane przy włączonym Internecie. Administratorzy z uprawnieniem Manage Server widzą też listę providerów, usage tokenów, błędy API, lokalny limit, długość historii, liczbę wiadomości SQLite, uptime i stan Discord. `/logs` pokazuje do 10 ostatnich błędów technicznych wyłącznie użytkownikowi wskazanemu przez `OWNER_USER_ID` w `.env`. Gdy zmienna jest pusta, komenda jest zablokowana dla wszystkich. Logi są przechowywane w pamięci, znikają po restarcie i są wysyłane prywatnie. Użytkownicy otrzymują krótkie komunikaty po ludzku, bez surowych odpowiedzi HTTP/JSON. Statystyki są liczone od uruchomienia procesu i nie są billingowym licznikiem Groq.

Ustaw `OWNER_USER_ID` na swoje numeryczne Discord User ID (włącz tryb deweloperski Discord, kliknij swój profil prawym przyciskiem i wybierz „Kopiuj identyfikator użytkownika”). Po zmianie `.env` zrestartuj bota.

## Prywatność

Historia jest wysyłana do dostawcy AI jako kontekst. `/reset` usuwa historię bieżącego kanału dla danego użytkownika, `/forgetme` usuwa wszystkie jego rekordy. Nie skonfigurowano backupów. Jeśli dodasz kopie zapasowe, musisz też uwzględnić usuwanie z nich danych. Nie udostępniaj pliku `.env`; klucze trzymaj poza repozytorium.

## Hosting 24/7

Projekt wymaga hostingu, który pozwala na stały proces Pythona i trwały dysk. Darmowe platformy mogą usypiać proces, wymagać karty, ograniczać transfer, naliczać opłaty za dodatki albo odzyskiwać nieaktywne zasoby. Nie da się uczciwie zagwarantować darmowego, niezawodnego hostingu 24/7. Przed wdrożeniem sprawdź warunki i ryzyko opłat. Nie obchodź usypiania sztucznym pingowaniem.

## Test lokalny

```bash
python -m compileall bot
pytest
```

Kod nie był testowany na Twoim koncie Discord ani na prawdziwych kluczach API. Najpierw uruchom go na prywatnym serwerze Discord. Sprawdź aktualne warunki dostawców API i hostingu przed wdrożeniem.

## Aktualizacje

Uruchamiaj jako zwykły użytkownik, nie root. Nie używaj automatycznego skryptu pobierającego kod z GitHuba i uruchamiającego go jako root. Przed aktualizacją sprawdź zmiany i zrób kopię bazy danych.
