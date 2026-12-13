import time
import httpx


class ProviderError(Exception):
    def __init__(self, message, limited=False, retry_after=300, user_message=None, diagnostic=None, code=None):
        super().__init__(message)
        self.limited = limited
        self.retry_after = retry_after
        self.user_message = user_message or message
        self.diagnostic = diagnostic or message
        self.code = code


class Provider:
    def __init__(self, name, url, key, models, max_tokens):
        self.name, self.url, self.key = name, url.rstrip("/"), key
        self.models, self.max_tokens = models, max_tokens
        self.cooldown_until = 0

    @property
    def enabled(self):
        return bool(self.url and self.key and self.models)

    def cooling(self):
        return time.time() < self.cooldown_until

    async def ask(self, model, messages, browser_search=False):
        if self.cooling():
            raise ProviderError(f"{self.name}: limit API — przerwa", True,
                                max(30, int(self.cooldown_until-time.time())))
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": 0.7,
        }
        # Groq Browser Search is available only on the GPT-OSS models.
        # It stays opt-in and tool_choice=auto lets the model decide per request.
        search_supported = model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
        if browser_search and self.name == "Groq" and search_supported:
            payload["tools"] = [{"type": "browser_search"}]
            payload["tool_choice"] = "auto"
            payload["reasoning_effort"] = "low"

        try:
            async with httpx.AsyncClient(timeout=90) as client:
                r = await client.post(
                    self.url + "/chat/completions",
                    headers={"Authorization": f"Bearer {self.key}"},
                    json=payload,
                )
        except (httpx.TimeoutException, httpx.NetworkError) as e:
            raise ProviderError(f"{self.name}: błąd połączenia ({type(e).__name__})")
        if r.status_code == 429:
            try:
                wait = max(30, min(86400, int(float(r.headers.get("retry-after", "1800")))))
            except ValueError:
                wait = 1800
            self.cooldown_until = time.time() + wait
            raise ProviderError(f"{self.name}: limit API (429)", True, wait)
        if r.status_code in (401, 403):
            raise ProviderError(f"{self.name}: błędny klucz API lub brak uprawnień ({r.status_code})")
        if r.status_code >= 500:
            raise ProviderError(f"{self.name}: błąd dostawcy ({r.status_code})")
        if r.is_error:
            try:
                error_data = r.json().get("error", {})
            except (ValueError, AttributeError):
                error_data = {}
            code = error_data.get("code") or error_data.get("type") or "http_error"
            detail = str(error_data.get("message") or r.reason_phrase)[:300]
            diagnostic = f"HTTP {r.status_code} | {code} | {detail}"
            if code == "context_length_exceeded":
                user_message = (
                    "Ta rozmowa zawiera za dużo wcześniejszych wiadomości, żeby model mógł ją przetworzyć. "
                    "Użyj /reset, aby zacząć od nowa, albo wyślij krótszą wiadomość."
                )
            elif code in {"rate_limit_exceeded", "rate_limit"}:
                user_message = "Usługa AI osiągnęła chwilowy limit zapytań. Spróbuj ponownie za chwilę."
            elif code in {"invalid_api_key", "authentication_error"} or r.status_code in (401, 403):
                user_message = "Usługa AI jest nieprawidłowo skonfigurowana. Administrator powinien sprawdzić klucz API."
            elif code == "tool_use_failed":
                user_message = "Nie udało się wykonać wyszukiwania internetowego. Spróbuj ponownie albo wyłącz wyszukiwanie komendą /internet enabled:false."
            else:
                user_message = "Usługa AI chwilowo nie może obsłużyć tego zapytania. Spróbuj ponownie później."
            raise ProviderError(
                f"{self.name}: {diagnostic}", user_message=user_message,
                diagnostic=f"{self.name}: {diagnostic}", code=code
            )
        try:
            data = r.json()
            message = data["choices"][0]["message"]
            text = message.get("content") or ""
            if isinstance(text, list):
                text = "".join(x.get("text", "") for x in text if isinstance(x, dict))
            text = str(text).strip()
            usage = data.get("usage") or {}
            tokens = {
                "prompt": int(usage.get("prompt_tokens") or 0),
                "completion": int(usage.get("completion_tokens") or 0),
                "total": int(usage.get("total_tokens") or 0),
            }
            executed = message.get("executed_tools") or data.get("executed_tools") or []
            searched = sum(
                1 for x in executed
                if isinstance(x, dict) and x.get("type") == "browser_search"
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError(f"{self.name}: nieoczekiwany format odpowiedzi")
        if not text:
            raise ProviderError(f"{self.name}: pusta odpowiedź")
        return text, tokens, searched
