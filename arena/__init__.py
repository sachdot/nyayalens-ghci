"""Phase 15 multi-model comparative benchmark and Model Arena support.

All inference is local Ollama only. No module in this package downloads models
or calls paid services.
"""
from __future__ import annotations

from pathlib import Path

VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parents[1]
