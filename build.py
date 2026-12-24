#!/usr/bin/env python3
"""feeds/ içindeki her scripti çalıştırır: feeds/ad.py -> public/ad.xml

Yeni feed eklemek için feeds/ klasörüne "-o DOSYA --self-url ADRES" kabul eden bir script koymak yeter.
Bir script hata verirse o feed'in eski hali korunur, diğerleri güncellenir ve çıkış kodu 1 olur.
"""
import html
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"


def main():
    base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost"
    PUBLIC.mkdir(exist_ok=True)
    failed, links = [], []
    for script in sorted((ROOT / "feeds").glob("*.py")):
        out, tmp = PUBLIC / f"{script.stem}.xml", PUBLIC / f"{script.stem}.new"
        print(f"== {script.stem}", flush=True)
        try:
            subprocess.run([sys.executable, script, "-o", tmp, "--self-url", f"{base}/{out.name}"],
                           check=True, timeout=600)
            ET.parse(tmp)  # bozuk XML yayınlanmasın
            tmp.replace(out)
        except Exception as e:
            print(f"HATA: {script.stem}: {e}", flush=True)
            failed.append(script.stem)
            tmp.unlink(missing_ok=True)
        if out.exists():
            title = ET.parse(out).getroot().findtext("channel/title") or script.stem
            links.append(f'<li><a href="{out.name}">{html.escape(title)}</a></li>')
    (PUBLIC / "index.html").write_text(
        '<!doctype html><html lang="tr"><meta charset="utf-8"><title>RSS feedleri</title>'
        f"<h1>RSS feedleri</h1><ul>{''.join(links)}</ul></html>\n", encoding="utf-8")
    if failed:
        sys.exit("Güncellenemeyen feedler: " + ", ".join(failed))


if __name__ == "__main__":
    main()
