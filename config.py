import os

from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
PREFIX = os.getenv("BOT_PREFIX", "!")
DB_PATH = os.getenv("DB_PATH", "giveaways.db")
SYNC_ON_START = os.getenv("SYNC_ON_START", "false").lower() in ("1", "true", "yes")

DEFAULT_COLOR = 0x5865F2
MAX_WINNERS = 50
MIN_DURATION = 10                  # seconds
MAX_DURATION = 60 * 60 * 24 * 365  # 1 year
