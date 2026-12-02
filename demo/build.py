"""Rebuild demo/index.html (a single-file, in-browser version of the journey) from the rule pack.
Run: python demo/build.py   Data comes from config/countries/jm/, so the demo stays in step with the app."""
import json
from pathlib import Path

import yaml

root = Path(__file__).resolve().parent.parent
d = root / "config" / "countries" / "jm"
load = lambda n: yaml.safe_load((d / n).read_text(encoding="utf-8"))
p, s, r, f, l = (load(n) for n in ("programmes.yaml", "scoring.yaml", "reference.yaml", "faqs.yaml", "lenders.yaml"))
data = {"programmes": p["programmes"], "version": p["version"], "scoring": s, "ref": r,
        "faqs": [{k: (v.strip() if isinstance(v, str) else v) for k, v in x.items()} for x in f["faqs"]],
        "lenders": l["lenders"],
        "locales": {c: json.loads((root / "app" / "locales" / f"{c}.json").read_text(encoding="utf-8")) for c in ("en", "es", "fr", "ht")}}
blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
html = (root / "demo" / "template.html").read_text(encoding="utf-8").replace("__DATA__", blob)
(root / "demo" / "index.html").write_text(html, encoding="utf-8")
print("wrote demo/index.html")
