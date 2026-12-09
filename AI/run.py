"""
Standalone Python launcher for Cerevia AI Backend.
Open the `Backend` folder directly in VS Code and run this file (F5 or `python run.py`).
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SITE_PACKAGES = BASE_DIR / ".site-packages"
if SITE_PACKAGES.exists() and str(SITE_PACKAGES) not in sys.path:
    sys.path.append(str(SITE_PACKAGES))

os.chdir(BASE_DIR)

import app  # noqa: E402, F401 - registers pure-Python SQLAlchemy loader
import uvicorn  # noqa: E402


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )
