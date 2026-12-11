"""Local settings. The data-source host lives in .env (gitignored), never in code."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def _load_env():
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            k, sep, v = line.partition("=")
            if sep and not k.strip().startswith("#"):
                os.environ.setdefault(k.strip(), v.strip())

_load_env()

def api_base():
    base = os.environ.get("DATA_API_BASE", "").rstrip("/")
    if not base:
        raise SystemExit("Set DATA_API_BASE in .env (see .env.example).")
    return base
