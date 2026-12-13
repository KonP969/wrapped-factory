#!/usr/bin/env python3
"""Zrzuty ekranu slajdów przez lokalny headless Chromium (bez Playwrighta, tylko stdlib).

Użycie:
  python3 scripts/screenshots.py --url http://127.0.0.1:8799/youtube/ --out /tmp/shots/yt-desktop \
      --slides 25 --quiz 14 --size 1440,900
  python3 scripts/screenshots.py --url http://127.0.0.1:8799/hermes/ --out /tmp/shots/h-mobile --slides 13 --quiz 12
  python3 scripts/screenshots.py --url http://127.0.0.1:8799/ --out /tmp/shots/cat --single catalog --size 390,844
Strony slajdów obsługują ?slide=N&static=1 (bez animacji, wszystko odsłonięte) i &reveal=1 (quiz).
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = str(Path.home())
CANDIDATES = [
    # headless-shell honours --window-size exactly (new headless clamps width to >=500px)
    HOME + "/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
    HOME + "/.cache/ms-playwright/chromium_headless_shell-*/chrome-linux/headless_shell",
    HOME + "/.cache/ms-playwright/chromium-*/chrome-linux64/chrome",
]


def find_chrome():
    """$WF_CHROME wins; then Playwright's default cache; then chromium/chrome on PATH."""
    env = os.environ.get("WF_CHROME")
    if env and Path(env).exists():
        return env
    for pat in CANDIDATES:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1]
    for name in ("chromium", "chromium-browser", "google-chrome"):
        p = shutil.which(name)
        if p:
            return p
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--slides", type=int, default=25)
    ap.add_argument("--size", default="390,844")
    ap.add_argument("--quiz", type=int, default=14, help="numer slajdu z quizem (zrzut po odsłonięciu); 0 = bez")
    ap.add_argument("--single", default=None, help="jeden zrzut całej strony (np. katalog) pod tą nazwą")
    ap.add_argument("--full-height", type=int, default=0, help="dla --single: wysokość okna (cała strona)")
    a = ap.parse_args()
    chrome = find_chrome()
    if not chrome:
        print("Nie znaleziono Chromium", file=sys.stderr)
        return 1
    print("chrome:", chrome)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="ytw-chrome-")
    if a.single:
        shots = [(a.single, None)]
    else:
        shots = [(f"{i:02d}", f"slide={i}&static=1") for i in range(1, a.slides + 1)]
        if a.quiz:
            shots.append((f"{a.quiz:02d}-reveal", f"slide={a.quiz}&static=1&reveal=1"))
    size = a.size
    if a.single and a.full_height:
        size = f"{a.size.split(',')[0]},{a.full_height}"
    for name, q in shots:
        path = out / f"{name}.png"
        mode = [] if "headless-shell" in chrome else ["--headless=new"]
        cmd = [chrome, *mode, "--no-sandbox", "--disable-gpu", f"--user-data-dir={profile}",
               "--hide-scrollbars", f"--window-size={size}",
               "--force-device-scale-factor=1", "--virtual-time-budget=3000",
               f"--screenshot={path}", f"{a.url}{'&' if '?' in a.url else '?'}{q}" if q else a.url]
        subprocess.run(cmd, capture_output=True, timeout=60)
        print(path, "OK" if path.exists() else "BRAK")
    shutil.rmtree(profile, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
