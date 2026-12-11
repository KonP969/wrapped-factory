#!/usr/bin/env python3
"""Arkusze kontaktowe ze zrzutów slajdów — tylko stdlib: składa HTML z <img> i fotografuje go Chromium.

Użycie:
  python3 scripts/contact_sheets.py --screens /tmp/shots/yt-desktop --out evidence --prefix youtube-desktop \\
      --layout grid      # 4 slajdy w siatce 2×2 (desktop)
  python3 scripts/contact_sheets.py --screens /tmp/shots/yt-mobile --out evidence --prefix youtube-mobile \\
      --layout row       # 4 slajdy obok siebie (mobile)
Bierze pliki NN.png (i NN-reveal.png na końcu), po --per na arkusz; --scale zmniejsza kafelki.
"""
from __future__ import annotations

import argparse
import html
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screenshots import find_chrome  # noqa: E402


def png_size(p: Path) -> tuple[int, int]:
    with open(p, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--screens", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--per", type=int, default=4)
    ap.add_argument("--layout", choices=["grid", "row"], default="grid")
    ap.add_argument("--scale", type=float, default=0.5)
    a = ap.parse_args(argv)
    chrome = find_chrome()
    if not chrome:
        print("Nie znaleziono Chromium", file=sys.stderr)
        return 1
    src = Path(a.screens).resolve()
    shots = sorted((p for p in src.glob("*.png") if re.fullmatch(r"\d\d(-reveal)?\.png", p.name)),
                   key=lambda p: ("reveal" in p.name, p.name))   # odsłonięty quiz na końcu
    if not shots:
        raise SystemExit(f"brak zrzutów w {src}")
    w0, h0 = png_size(shots[0])
    tw, th = int(w0 * a.scale), int(h0 * a.scale)
    cols = 2 if a.layout == "grid" else a.per
    gap, label = 14, 22
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for n, start in enumerate(range(0, len(shots), a.per), 1):
        group = shots[start:start + a.per]
        rows = (len(group) + cols - 1) // cols
        W = cols * tw + (cols + 1) * gap
        H = rows * (th + label) + (rows + 1) * gap
        tiles = "".join(
            f'<figure><figcaption>{html.escape(p.stem.replace("-reveal", " · quiz odsłonięty"))}</figcaption>'
            f'<img src="{p.as_uri()}" width="{tw}" height="{th}"></figure>' for p in group)
        page = (f"<!doctype html><meta charset=utf-8><style>body{{margin:0;background:#1a1a1a;width:{W}px;height:{H}px;"
                f"display:grid;grid-template-columns:repeat({cols},{tw}px);gap:{gap}px;padding:{gap}px;box-sizing:border-box;"
                f"align-content:start}}figure{{margin:0}}figcaption{{font:12px monospace;color:#eeeae2;height:{label}px}}"
                f"img{{display:block;outline:1px solid #333}}</style>{tiles}")
        with tempfile.TemporaryDirectory(prefix="wf-sheet-") as tmp:
            hp = Path(tmp) / "sheet.html"
            hp.write_text(page, encoding="utf-8")
            target = (out / f"{a.prefix}-{n}.png").resolve()
            mode = [] if "headless-shell" in chrome else ["--headless=new"]
            subprocess.run([chrome, *mode, "--no-sandbox", "--disable-gpu", f"--user-data-dir={tmp}/prof",
                            "--hide-scrollbars", f"--window-size={W},{H}", "--force-device-scale-factor=1",
                            "--allow-file-access-from-files", f"--screenshot={target}", hp.as_uri()],
                           capture_output=True, timeout=60)
        print(target, "OK" if target.exists() else "BRAK")
        written.append(target)
    return 0 if all(p.exists() for p in written) else 1


if __name__ == "__main__":
    sys.exit(main())
