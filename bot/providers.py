import time
import httpx

class ProviderError(Exception):
    def __init__(self, message, limited=False, retry_after=300):
        super().__init__(message)
        self.limited = limited
        self.retry_after = retry_after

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

    async def ask(self, model, messages):
        if self.cooling():
            raise ProviderError(f"{self.name}: limit API — przerwa", True,
                                max(30, int(self.cooldown_until-time.time())))
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                r = await client.post(
                    self.url + "/chat/completions",
                    headers={"Authorization": f"Bearer {self.key}"},
                    json={"model": model, "messages": messages,
                          "max_tokens": self.max_tokens, "temperature": 0.7},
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
            raise ProviderError(f"{self.name}: HTTP {r.status_code}: {r.text[:250]}")
        try:
            text = r.json()["choices"][0]["message"]["content"]
            if isinstance(text, list):
                text = "".join(x.get("text", "") for x in text if isinstance(x, dict))
            text = str(text).strip()
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError(f"{self.name}: nieoczekiwany format odpowiedzi")
        if not text:
            raise ProviderError(f"{self.name}: pusta odpowiedź")
        return text
