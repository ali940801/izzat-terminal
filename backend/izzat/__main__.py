import os

import uvicorn

from . import core  # noqa: F401  (loads .env)

if __name__ == "__main__":
    uvicorn.run("izzat.app:app", host=os.environ.get("IZZAT_HOST", "127.0.0.1"), port=int(os.environ.get("IZZAT_PORT", 8400)), log_level="warning")
