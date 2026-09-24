"""Plantdossiers als flat files: één JSON per plant in data/dossiers, media in data/media/<plant_id>/.

Een dossier bevat een tijdlijn van beelden met per beeld de feature-state, de Jev-uitkomsten met
betrouwbaarheden, het advies, de datum en de positie. Dossiers zijn filterbaar op soort, status en locatie.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path


def _slug(tekst: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", tekst.lower()).strip("-")
    return s[:40] or "plant"


def _nu() -> str:
    return datetime.now().isoformat(timespec="seconds")


def dossier_map(data_map: Path) -> Path:
    return Path(data_map) / "dossiers"


def _pad(data_map: Path, plant_id: str) -> Path:
    return dossier_map(data_map) / f"{plant_id}.json"


def bewaar(data_map: Path, dossier: dict) -> None:
    """Atomair wegschrijven (tijdelijk bestand + rename) zodat een dossier nooit half geschreven is."""
    dossier["bijgewerkt"] = _nu()
    pad = _pad(data_map, dossier["plant_id"])
    pad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pad.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(dossier, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, pad)


def laad(data_map: Path, plant_id: str) -> dict | None:
    pad = _pad(data_map, plant_id)
    if not pad.exists():
        return None
    try:
        return json.loads(pad.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def nieuw(data_map: Path, naam: str) -> dict:
    naam = naam.strip() or "Plant zonder naam"
    plant_id = f"{_slug(naam)}-{uuid.uuid4().hex[:6]}"
    dossier = {
        "plant_id": plant_id,
        "naam": naam,
        "aangemaakt": _nu(),
        "bijgewerkt": _nu(),
        "soort": None,
        "soort_betrouwbaarheid": None,
        "status": None,
        "gezondheid": None,
        "positie": None,
        "tijdlijn": [],
    }
    bewaar(data_map, dossier)
    (Path(data_map) / "media" / plant_id).mkdir(parents=True, exist_ok=True)
    return dossier


def zoek_op_naam(data_map: Path, naam: str) -> dict | None:
    naam_l = naam.strip().lower()
    for d in alle(data_map):
        if d["naam"].strip().lower() == naam_l:
            return d
    return None


def zoek_of_maak(data_map: Path, naam: str | None, plant_id: str | None = None) -> dict:
    """Vind een dossier op id of naam; maak anders een nieuw dossier."""
    if plant_id:
        d = laad(data_map, plant_id)
        if d:
            return d
    if naam:
        d = zoek_op_naam(data_map, naam)
        if d:
            return d
    return nieuw(data_map, naam or "Plant zonder naam")


def alle(data_map: Path) -> list[dict]:
    dossiers = []
    for pad in sorted(dossier_map(data_map).glob("*.json")):
        try:
            dossiers.append(json.loads(pad.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    dossiers.sort(key=lambda d: d.get("bijgewerkt") or "", reverse=True)
    return dossiers


def voeg_beeld_toe(data_map: Path, dossier: dict, record: dict) -> dict:
    """Voeg een beeldrecord toe aan de tijdlijn en werk de samenvatting van het dossier bij."""
    dossier["tijdlijn"].append(record)
    dossier["tijdlijn"].sort(key=lambda r: (r.get("datum_opname") or r.get("datum_analyse") or ""))
    jev = record.get("jev")
    if jev and "antwoorden" in jev:
        a = jev["antwoorden"]
        dossier["soort"] = a["soort"]["waarde"]
        dossier["soort_betrouwbaarheid"] = a["soort"]["betrouwbaarheid"]
        dossier["gezondheid"] = a["gezondheid"]["waarde"]
    dossier["status"] = record.get("status")
    pos = record.get("positie") or {}
    if pos.get("code"):
        dossier["positie"] = {"code": pos["code"], "kap": pos["kap"], "rij": pos["rij"], "vak": pos["vak"], "bron": pos["bron"]}
    elif dossier.get("positie") is None and pos.get("gps"):
        dossier["positie"] = {"code": None, "kap": None, "rij": None, "vak": None, "bron": "gps-buiten-plattegrond", "gps": pos["gps"]}
    bewaar(data_map, dossier)
    return dossier


def voorgaande_state(dossier: dict, datum_opname: str | None) -> tuple[dict | None, str | None]:
    """De feature-state en datum van het chronologisch voorgaande beeld (voor de groeimaat).

    De tijdlijn is gesorteerd op opnamedatum; het voorgaande beeld is het laatste beeld met een
    opnamedatum vóór (of gelijk aan) de huidige, zodat de analysevolgorde er niet toe doet.
    """
    kandidaat = (None, None)
    for r in dossier.get("tijdlijn", []):
        if not r.get("state"):
            continue
        datum = r.get("datum_opname") or r.get("datum_analyse") or ""
        if datum_opname and datum > datum_opname:
            break
        kandidaat = (r["state"], datum)
    return kandidaat


def gewashistorie(dossier: dict, maximum: int = 5) -> list[dict]:
    """Compacte historie van eerdere Jev-uitkomsten voor de context in de state."""
    uit = []
    for r in dossier.get("tijdlijn", [])[-maximum:]:
        jev = r.get("jev") or {}
        a = jev.get("antwoorden") or {}
        if not a:
            continue
        uit.append(
            {
                "datum": r.get("datum_opname") or r.get("datum_analyse"),
                "soort": a["soort"]["waarde"],
                "gezondheid": a["gezondheid"]["waarde"],
                "ziektecategorie": a["ziektecategorie"]["waarde"],
                "ernst": a["ernst"]["waarde"],
            }
        )
    return uit


def filter_dossiers(dossiers: list[dict], soort: str | None = None, status: str | None = None, locatie: str | None = None) -> list[dict]:
    """Filter op soort (exact), status (exact) en locatie (prefix van de code, bijv. 'KAP2' of 'KAP2-RIJ14')."""
    uit = []
    for d in dossiers:
        if soort and (d.get("soort") or "") != soort:
            continue
        if status and (d.get("status") or "") != status:
            continue
        if locatie:
            code = ((d.get("positie") or {}).get("code") or "").upper()
            if not code.startswith(locatie.strip().upper()):
                continue
        uit.append(d)
    return uit


def beschikbare_filters(dossiers: list[dict]) -> dict:
    """Unieke waarden voor de filterkeuzelijsten."""
    soorten = sorted({d["soort"] for d in dossiers if d.get("soort")})
    statussen = sorted({d["status"] for d in dossiers if d.get("status")})
    locaties = sorted({(d.get("positie") or {}).get("code") for d in dossiers if (d.get("positie") or {}).get("code")})
    kappen = sorted({c.split("-")[0] for c in locaties})
    return {"soorten": soorten, "statussen": statussen, "locaties": locaties, "kappen": kappen}
