"""Write local platform credentials once. Never print secrets."""
from pathlib import Path
from secrets import token_urlsafe
import os

path = Path(__file__).resolve().parents[1] / ".env.platform"
with path.open("x", encoding="ascii") as f:
    os.chmod(path, 0o600)
    for name in ("POSTGRES_PASSWORD", "STORAGE_KEY", "ADMIN_PASSWORD"):
        f.write(f"{name}={token_urlsafe(32)}\n")
print("Created .env.platform. Keep it private and back it up before importing files.")
