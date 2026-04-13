import os
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    val = os.getenv(key, "").strip()
    if not val:
        raise RuntimeError(f"config: {key} is required")
    return val


DATABASE_URL: str = _require("DATABASE_URL")
JWT_SECRET: str = _require("JWT_SECRET")
if len(JWT_SECRET) < 16:
    raise RuntimeError("config: JWT_SECRET must be at least 16 characters")

API_PORT: int = int(os.getenv("API_PORT", "8080"))
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "info").upper()
SEED: bool = os.getenv("SEED", "false").lower() == "true"
