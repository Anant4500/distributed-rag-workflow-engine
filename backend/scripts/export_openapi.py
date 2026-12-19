"""Write the API's OpenAPI schema to frontend/src/api/openapi.json.

The frontend generates its TypeScript types from that file (`npm run gen:api`), so the browser
code always matches the real request/response shapes. CI re-runs both steps and fails if the
committed files are out of date.

Usage (from backend/):  uv run python scripts/export_openapi.py
"""

import json
import os
import sys
from pathlib import Path

# Building the schema never connects to anything, but Settings requires these values to exist.
os.environ.setdefault("DB_APP_PASSWORD", "not-used-for-openapi-export")
os.environ.setdefault("JWT_SECRET", "not-used-for-openapi-export-" + "x" * 32)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app  # noqa: E402

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "openapi.json"


def main() -> None:
    schema = create_app().openapi()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    # newline="\n": identical bytes on Windows and Linux, so CI's comparison is reliable.
    OUTPUT.write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
