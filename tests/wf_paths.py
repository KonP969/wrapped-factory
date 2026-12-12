"""Wspólne ścieżki i ładowanie adapterów pod unikalnymi nazwami (każdy adapter ma extract.py)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YT = ROOT / "adapters" / "youtube_takeout"
HERMES = ROOT / "adapters" / "hermes_state"
GH = ROOT / "adapters" / "github_public"
THEME = ROOT / "themes" / "noir"
SCRIPTS = ROOT / "scripts"


def load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def yt_extract():
    return load("yt_extract", YT / "extract.py")


def yt_fixture():
    return load("yt_make_fixture", YT / "make_fixture.py")


def hermes_extract():
    return load("hermes_extract", HERMES / "extract.py")


def hermes_fixture():
    return load("hermes_make_fixture", HERMES / "make_fixture.py")


def gh_extract():
    return load("gh_extract", GH / "extract.py")


def gh_fixture():
    return load("gh_make_fixture", GH / "make_fixture.py")


ANY = ROOT / "adapters" / "any_file"


def any_extract():
    return load("any_extract", ANY / "extract.py")


def any_fixture():
    return load("any_make_fixture", ANY / "make_fixture.py")


def screenshots():
    return load("wf_screenshots", SCRIPTS / "screenshots.py")


def build_showcase():
    return load("wf_build_showcase", SCRIPTS / "build_showcase.py")
