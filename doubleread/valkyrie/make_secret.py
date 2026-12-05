"""Build the one JSON secret Valkyrie needs from doubleread/.env and print it to stdout (never to a file).

  python valkyrie/make_secret.py | valk secret set doubleread-keys
"""
import json
import sys
from pathlib import Path

KEYS = ["ANTHROPIC_API_KEY", "MODAL_ENDPOINT_URL", "MODAL_PROXY_TOKEN_ID", "MODAL_PROXY_TOKEN_SECRET", "MODAL_MODEL", "AI_GATEWAY_API_KEY"]
env = {}
for line in (Path(__file__).resolve().parent.parent / ".env").read_text(encoding="utf-8-sig").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
missing = [k for k in KEYS[:4] if not env.get(k)]
if missing:
    sys.exit(f"missing in .env: {', '.join(missing)}")
sys.stdout.write(json.dumps({k: env.get(k, "") for k in KEYS}))
