#!/usr/bin/env python3
"""Print what is inside every file in raw/ so you can tell which is which.

Usage:  python inspect_raw.py raw
"""
import sys
import zipfile
from pathlib import Path

import pandas as pd


def read_any(p: Path):
    for enc in ("utf-8-sig", "latin-1"):
        try:
            if p.suffix.lower() in (".xlsx", ".xls"):
                return pd.read_excel(p, nrows=5)
            return pd.read_csv(p, nrows=5, encoding=enc, sep=None, engine="python")
        except Exception as e:  # try next encoding
            err = e
    raise err


root = Path(sys.argv[1] if len(sys.argv) > 1 else "raw")
for p in sorted(root.iterdir()):
    kb = p.stat().st_size / 1024
    print("=" * 78)
    print(f"{p.name}   ({kb:,.0f} KB)")
    suf = p.suffix.lower()
    if suf == ".zip":
        with zipfile.ZipFile(p) as z:
            print("  zip contents:", ", ".join(z.namelist()[:15]))
    elif suf in (".kml", ".pdf"):
        print(f"  {suf} file: skipped (not needed by clean_data.py)")
    else:
        try:
            df = read_any(p)
            print("  columns:", list(df.columns))
            print(df.head(3).to_string(max_colwidth=25))
        except Exception as e:
            print("  could not read as table:", e)