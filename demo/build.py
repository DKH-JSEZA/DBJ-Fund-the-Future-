"""Rebuild demo/index.html (a single-file, in-browser version of the journey) from the rule pack.
Run: python demo/build.py   Data comes from config/countries/jm/, so the demo stays in step with the app."""
import base64
import json
import re
from pathlib import Path

import yaml

root = Path(__file__).resolve().parent.parent
d = root / "config" / "countries" / "jm"
load = lambda n: yaml.safe_load((d / n).read_text(encoding="utf-8"))
p, s, r, f, l = (load(n) for n in ("programmes.yaml", "scoring.yaml", "reference.yaml", "faqs.yaml", "lenders.yaml"))
data = {"programmes": p["programmes"], "version": p["version"], "scoring": s, "ref": r,
        "faqs": [{k: (v.strip() if isinstance(v, str) else v) for k, v in x.items()} for x in f["faqs"]],
        "lenders": l["lenders"],
        "locales": {c: json.loads((root / "app" / "locales" / f"{c}.json").read_text(encoding="utf-8")) for c in ("en", "jam", "es", "fr", "ht")},
        "fx": load("fx.yaml"),
        "illus": {n: "data:image/svg+xml;base64," + base64.b64encode((root / "app/static/img/illus" / f"{n}.svg").read_bytes()).decode()
                  for n in ("baker", "builder", "officer")},
        "photos": {n: "data:image/jpeg;base64," + base64.b64encode((root / "app/static/img/photos" / f"{n}.jpg").read_bytes()).decode()
                   for n in ("hero", "owner", "rebuild", "fisher", "market", "vendor", "butcher", "support") if (root / "app/static/img/photos" / f"{n}.jpg").exists()}}
blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
icons = re.sub(r"\{#.*?#\}", "", (root / "app/templates/_icons.html").read_text(encoding="utf-8"), flags=re.S).strip()
scene = re.search(r'<svg class="scene".*?</svg>', (root / "app/templates/home.html").read_text(encoding="utf-8"), re.S).group(0)
html = ((root / "demo" / "template.html").read_text(encoding="utf-8")
        .replace("__DATA__", blob).replace("<!--ICONS-->", icons).replace("<!--SCENE-->", scene))
(root / "demo" / "index.html").write_text(html, encoding="utf-8")
print("wrote demo/index.html")
