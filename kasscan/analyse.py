"""Analyseflow per beeld: feature-extractie -> Jev-beslissingen -> advies -> dossier.

Elke stap is los, zodat een mislukte Jev-aanroep het beeld niet verliest: het record wordt dan
met status 'AI-beoordeling mislukt' en een Nederlandse melding in het dossier bewaard.
"""

from __future__ import annotations

import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path

import cv2

from kasscan import dossier as dossiers
from kasscan import inladen, positie
from kasscan.advies import stel_advies_samen
from kasscan.features import BeeldFout, extraheer_features, laad_beeld, vergelijk_groei
from kasscan.jev_client import JevFout, beoordeel_state

log = logging.getLogger("kasscan.analyse")

STATUS_AI_MISLUKT = "AI-beoordeling mislukt"
STATUS_BEELD_MISLUKT = "beeld onleesbaar"


def _dagen_tussen(a: str | None, b: str | None) -> float | None:
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 86400.0
    except (TypeError, ValueError):
        return None


def analyseer_item(item: dict, data_map: Path, config) -> dict:
    """Verwerk één wachtrij-item volledig. Geeft het beeldrecord terug (ook bij nette fouten)."""
    data_map = Path(data_map)
    meldingen: list[str] = []
    beeld_id = uuid.uuid4().hex[:10]
    nu = datetime.now().isoformat(timespec="seconds")
    record = {
        "beeld_id": beeld_id,
        "bestandsnaam": item["bestandsnaam"],
        "bron": item["bron"],
        "video_tijd_s": item.get("video_tijd_s"),
        "datum_analyse": nu,
        "datum_opname": None,
        "status": None,
        "meldingen": meldingen,
        "mediapad": None,
        "exif": None,
        "positie": None,
        "state": None,
        "jev": None,
        "advies": None,
    }

    # 1. Beeld laden
    try:
        bgr = laad_beeld(item["pad"])
    except BeeldFout as fout:
        log.warning("Beeld onleesbaar (%s): %s", item["bestandsnaam"], fout)
        record["status"] = STATUS_BEELD_MISLUKT
        meldingen.append(str(fout))
        inladen.verwijder_item(data_map, item["item_id"])
        return record

    # 2. EXIF en datum (videoframes hebben geen EXIF; dan geldt het moment van inladen)
    exif = positie.lees_exif(item["origineel"]) if item["bron"] == "foto" else {"datum_opname": None, "camera": None, "gps": None, "exif_aanwezig": False}
    record["exif"] = exif
    record["datum_opname"] = exif.get("datum_opname") or item.get("toegevoegd") or nu
    if item["bron"] == "foto" and not exif.get("exif_aanwezig"):
        meldingen.append("Geen EXIF-gegevens in dit beeld; de datum van inladen is gebruikt als opnamedatum.")

    # 3. Positie (marker, GPS, handmatig)
    gevonden = positie.herken_markers(bgr, config["KAS"])
    pos = positie.bepaal_positie(exif, gevonden, item.get("positie_handmatig"), config["KAS"])
    record["positie"] = pos
    if pos.get("melding"):
        meldingen.append(pos["melding"])

    # 4. Dossier bepalen (op id, naam of positiecode) en groei t.o.v. eerdere beelden
    naam = item.get("plant_naam") or (pos.get("code") and f"Plant {pos['code']}") or Path(item["bestandsnaam"]).stem
    d = dossiers.zoek_of_maak(data_map, naam, item.get("plant_id"))
    eerder_state, eerder_datum = dossiers.voorgaande_state(d, record["datum_opname"])

    # 5. Feature-extractie -> JSON-state met context
    state = extraheer_features(bgr)
    state["groei_tov_eerder"] = vergelijk_groei(state, eerder_state, _dagen_tussen(eerder_datum, record["datum_opname"]))
    state["context"] = {
        "datum_opname": record["datum_opname"],
        "bron": item["bron"],
        "positie": {"code": pos.get("code"), "bron": pos.get("bron")},
        "gewashistorie": dossiers.gewashistorie(d),
        "aantal_eerdere_beelden": len(d.get("tijdlijn", [])),
    }
    record["state"] = state

    # 6. Media bewaren (uniform als JPEG in de mediamap van de plant)
    media_map = data_map / "media" / d["plant_id"]
    media_map.mkdir(parents=True, exist_ok=True)
    mediapad = media_map / f"{beeld_id}.jpg"
    if Path(item["pad"]).suffix.lower() in (".jpg", ".jpeg"):
        shutil.copyfile(item["pad"], mediapad)
    else:
        cv2.imwrite(str(mediapad), bgr, [cv2.IMWRITE_JPEG_QUALITY, 90])
    record["mediapad"] = f"{d['plant_id']}/{beeld_id}.jpg"

    # 7. Jev-beslissingen in één request, daarna advies uit de bibliotheek
    try:
        uitkomsten = beoordeel_state(state, config)
        record["jev"] = uitkomsten
        record["status"] = uitkomsten["status"]
        record["advies"] = stel_advies_samen(uitkomsten)
    except JevFout as fout:
        record["status"] = STATUS_AI_MISLUKT
        record["jev"] = {"fout": fout.melding, "soort": fout.soort, "oorzaak": fout.oorzaak, "model": config["JEV_MODEL"]}
        meldingen.append(fout.melding)
        log.warning("Jev-beoordeling mislukt voor %s (%s): %s", item["bestandsnaam"], fout.soort, fout.melding)

    # 8. In het dossier loggen en uit de wachtrij halen
    dossiers.voeg_beeld_toe(data_map, d, record)
    record["plant_id"] = d["plant_id"]
    record["plant_naam"] = d["naam"]
    inladen.verwijder_item(data_map, item["item_id"])
    log.info("Beeld %s geanalyseerd voor %s: status '%s'", item["bestandsnaam"], d["naam"], record["status"])
    return record


def analyseer_wachtrij(data_map: Path, config, item_ids: list[str] | None = None) -> list[dict]:
    """Analyseer alle (of de opgegeven) wachtrij-items. Elk item apart, zodat één fout de rest niet blokkeert."""
    items = inladen.lijst_wachtrij(data_map)
    if item_ids:
        items = [i for i in items if i["item_id"] in set(item_ids)]
    return [analyseer_item(item, data_map, config) for item in items]
