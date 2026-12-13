import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def csv(name, default=""):
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


@dataclass(frozen=True)
class Config:
    token: str
    groq_key: str
    groq_models: list[str]
    fallback_url: str
    fallback_key: str
    fallback_models: list[str]
    guild_id: int | None
    channel_id: int | None
    db_path: str
    history: int
    max_tokens: int
    rpm: int
    owner_user_id: int | None

    @classmethod
    def load(cls):
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token:
            raise RuntimeError("Uzupełnij DISCORD_TOKEN w pliku .env")
        guild = os.getenv("DISCORD_GUILD_ID", "").strip()
        channel = os.getenv("ALLOWED_CHANNEL_ID", "").strip()
        owner = os.getenv("OWNER_USER_ID", "").strip()
        return cls(
            token, os.getenv("GROQ_API_KEY", "").strip(),
            csv("GROQ_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b"),
            os.getenv("FALLBACK_API_BASE", "").strip().rstrip("/"),
            os.getenv("FALLBACK_API_KEY", "").strip(), csv("FALLBACK_MODELS"),
            int(guild) if guild else None, int(channel) if channel else None,
            os.getenv("DATABASE_PATH", "data/bot.sqlite3"),
            max(0, int(os.getenv("MAX_HISTORY_MESSAGES", "16"))),
            max(100, int(os.getenv("MAX_OUTPUT_TOKENS", "900"))),
            max(1, int(os.getenv("USER_REQUESTS_PER_MINUTE", "5"))),
            int(owner) if owner.isdigit() else None,
        )
