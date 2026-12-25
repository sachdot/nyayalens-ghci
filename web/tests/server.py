"""Run the local API with a temporary database and no execution worker."""
import shutil
import sys
import tempfile
from pathlib import Path

import uvicorn

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from api.main import create_app

with tempfile.TemporaryDirectory() as tmp:
    clone = Path(tmp) / "browser.sqlite3"
    shutil.copyfile(root / "nyayalens.sqlite3", clone)
    uvicorn.run(create_app(clone, worker=False),host="127.0.0.1",port=8000,log_level="warning")
