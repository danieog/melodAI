"""MelodAI web app: the record player page plus the recommendation API.

    py src/app.py        then open http://127.0.0.1:8501

Set MELODAI_API_URL to use a separate ranking service instead of ranking here.
"""
import os

import uvicorn
from dotenv import load_dotenv

from melodai.services.web import create_app


def main() -> None:
    load_dotenv()
    uvicorn.run(
        create_app(),
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8501")),
    )


if __name__ == "__main__":
    main()
