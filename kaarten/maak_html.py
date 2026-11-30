"""Maakt kaarten/kaarten.html uit transitiekaart.yaml en de lenzen.

Gebruik: python3 kaarten/maak_html.py
De pagina leest niets zelf; alle inhoud staat als JSON in de pagina.
"""
import json
from pathlib import Path

import yaml

MAP = Path(__file__).parent
kaart = yaml.safe_load((MAP / "transitiekaart.yaml").read_text(encoding="utf-8"))
lenzen = [
    yaml.safe_load(p.read_text(encoding="utf-8"))
    for p in sorted((MAP / "domeinen").glob("*/lens.yaml"))
    if not p.parent.name.startswith("_")
]
data = json.dumps({"kaart": kaart, "lenzen": lenzen}, ensure_ascii=False, default=str)
html = (MAP / "kaarten_sjabloon.html").read_text(encoding="utf-8").replace("/*DATA*/null", data)
(MAP / "kaarten.html").write_text(html, encoding="utf-8")
print("kaarten/kaarten.html geschreven")
