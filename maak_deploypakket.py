"""Maak een deploy-zip van KasScan en sluit dotfiles, .env*, .git/ en runtime-gegevens expliciet uit.

Gebruik: python maak_deploypakket.py [uitvoer.zip]
"""

from __future__ import annotations

import fnmatch
import sys
import zipfile
from pathlib import Path

BASIS = Path(__file__).resolve().parent

# Expliciete uitsluitingen (naast .deployignore): nooit geheimen of git-historie meenemen.
ALTIJD_UIT = [".env", ".env.*", ".git", ".git/*", ".*", "data", "data/*", "gauntlet/resultaten", "gauntlet/resultaten/*", "__pycache__", "*.pyc", ".venv", ".venv/*"]


def lees_deployignore() -> list[str]:
    pad = BASIS / ".deployignore"
    patronen = list(ALTIJD_UIT)
    if pad.exists():
        for regel in pad.read_text(encoding="utf-8").splitlines():
            regel = regel.strip()
            if regel and not regel.startswith("#"):
                patronen.append(regel.rstrip("/"))
                patronen.append(regel.rstrip("/") + "/*")
    return patronen


def uitgesloten(relatief: str, patronen: list[str]) -> bool:
    delen = relatief.split("/")
    if any(deel.startswith(".") for deel in delen):
        return True  # dotfiles en dotmappen altijd uitsluiten
    return any(fnmatch.fnmatch(relatief, p) or fnmatch.fnmatch(delen[-1], p) for p in patronen)


def maak_pakket(uitvoer: Path) -> tuple[list[str], list[str]]:
    patronen = lees_deployignore()
    meegenomen, overgeslagen = [], []
    with zipfile.ZipFile(uitvoer, "w", zipfile.ZIP_DEFLATED) as zf:
        for pad in sorted(BASIS.rglob("*")):
            if pad == uitvoer or pad.is_dir():
                continue
            rel = pad.relative_to(BASIS).as_posix()
            if uitgesloten(rel, patronen):
                overgeslagen.append(rel)
                continue
            zf.write(pad, rel)
            meegenomen.append(rel)
    return meegenomen, overgeslagen


if __name__ == "__main__":
    doel = Path(sys.argv[1]) if len(sys.argv) > 1 else BASIS / "kasscan_deploy.zip"
    mee, over = maak_pakket(doel)
    print(f"Deploypakket: {doel} ({len(mee)} bestanden)")
    print("Uitgesloten (o.a.):", ", ".join(o for o in over if o.startswith(".env") or o.startswith(".git/"))[:300] or "geen")
