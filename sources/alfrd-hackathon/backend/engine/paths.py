"""Repo-relative data locations (no absolute home paths)."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACK = Path(os.environ.get("KK_DATA_PACK", REPO_ROOT / "data" / "keane-keith-pack"))

Q2_DIR = PACK / "worked-examples" / "larkhall"
Q3_DIR = PACK / "clients" / "larkhall"
THIS_WEEK_DIR = PACK / "this-week" / "larkhall"
FX_DIR = PACK / "reference" / "exchange_rates"
HMRC_Q2_RETURN = PACK / "firm" / "hmrc-api" / "vat-return-26A2-larkhall.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def rel(path: Path) -> str:
    """Path relative to the data pack, used as `source_file` in provenance."""
    try:
        return str(Path(path).resolve().relative_to(PACK.resolve()))
    except ValueError:
        return str(path)
