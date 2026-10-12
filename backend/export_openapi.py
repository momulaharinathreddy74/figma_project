"""Write FastAPI's OpenAPI schema to a file, for `npm run gen:api` (openapi-typescript) in frontend/.

    python export_openapi.py ../frontend/openapi.json

Needs no running server and no secrets: importing main only builds the app (the Supabase client is not called), so
placeholder values stand in when backend/.env has none.  Every route is also served under /api, which is the address
the front end calls, so the schema's server is /api."""
import json
import os
import sys

os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
os.environ.setdefault("SUPABASE_KEY", "placeholder")

import main  # noqa: E402


def export(path: str) -> None:
    schema = main.app.openapi()
    schema["servers"] = [{"url": "/api"}]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(schema, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    export(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
