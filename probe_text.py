#!/usr/bin/env python3
"""Diagnostic: fetch URLs the way scrape.py does and save the extracted agenda text heads."""
import json, sys
from pathlib import Path
import scrape
out = []
for u in sys.argv[2:]:
    try:
        b = scrape.fetch(u)
        t = scrape.pdf_text(b)
        out.append({"url": u, "bytes": len(b), "head": t[:3500], "cases": [i["case"] for i in scrape.extract_items(t)],
                    "hits": [" ".join(l.split())[:200] for l in t.splitlines() if __import__("re").search(r"rezon|special use|annex|site plan|subdivision|conditional|preliminary plat|\\b[A-Z]{2,4}[- ]?\\d{2,4}-\\d{1,3}\\b", l, __import__("re").I)][:40]})
    except Exception as e:
        out.append({"url": u, "error": str(e)})
p = Path(__file__).parent / "data" / "probe"; p.mkdir(parents=True, exist_ok=True)
(p / f"{sys.argv[1]}.json").write_text(json.dumps(out, indent=2))
