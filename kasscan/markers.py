"""Markergenerator: printbare positiemarkers (ArUco) met leesbare codering (KAP2-RIJ14-VAK3).

De koppeling tussen marker-id en positiecode is deterministisch afgeleid van de kasconfiguratie,
zodat een marker altijd naar dezelfde kap/rij/vak wijst. Bij het genereren van een PDF wordt de
gebruikte koppeling ook als JSON weggeschreven (data/markers/markers.json) ter referentie.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import cv2
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ARUCO_DICT_ID = cv2.aruco.DICT_5X5_1000  # 1000 unieke, robuuste markers
CODE_PATROON = re.compile(r"^KAP(\d+)-RIJ(\d+)-VAK(\d+)$")


def aruco_dictionary():
    return cv2.aruco.getPredefinedDictionary(ARUCO_DICT_ID)


def maak_code(kap: int, rij: int, vak: int) -> str:
    return f"KAP{kap}-RIJ{rij}-VAK{vak}"


def parse_code(code: str) -> dict | None:
    """'KAP2-RIJ14-VAK3' -> {'kap': 2, 'rij': 14, 'vak': 3}; None als de code niet klopt."""
    m = CODE_PATROON.match(code.strip().upper())
    if not m:
        return None
    return {"kap": int(m.group(1)), "rij": int(m.group(2)), "vak": int(m.group(3))}


def id_voor_positie(kap: int, rij: int, vak: int, kas: dict) -> int:
    """Marker-id (0-based) voor een positie. Volgorde: kap, dan rij, dan vak."""
    r, v = kas["rijen_per_kap"], kas["vakken_per_rij"]
    if not (1 <= kap <= kas["aantal_kappen"] and 1 <= rij <= r and 1 <= vak <= v):
        raise ValueError(f"Positie kap {kap} / rij {rij} / vak {vak} valt buiten de kasplattegrond.")
    return (kap - 1) * r * v + (rij - 1) * v + (vak - 1)


def positie_voor_id(marker_id: int, kas: dict) -> dict | None:
    """Omgekeerde koppeling: marker-id -> {'kap','rij','vak','code'}; None als het id niet in de kas past."""
    r, v = kas["rijen_per_kap"], kas["vakken_per_rij"]
    totaal = kas["aantal_kappen"] * r * v
    if not (0 <= marker_id < totaal):
        return None
    kap = marker_id // (r * v) + 1
    rest = marker_id % (r * v)
    rij = rest // v + 1
    vak = rest % v + 1
    return {"kap": kap, "rij": rij, "vak": vak, "code": maak_code(kap, rij, vak)}


def marker_afbeelding(marker_id: int, pixels: int = 400, rand: int = 40) -> Image.Image:
    """Marker als PIL-afbeelding met witte rand (nodig voor betrouwbare herkenning)."""
    img = cv2.aruco.generateImageMarker(aruco_dictionary(), int(marker_id), pixels)
    img = cv2.copyMakeBorder(img, rand, rand, rand, rand, cv2.BORDER_CONSTANT, value=255)
    return Image.fromarray(img)


def genereer_markers_pdf(kas: dict, kap: int, rij_van: int, rij_tot: int, vakken: list[int] | None, uitvoerpad: Path) -> list[dict]:
    """Maak een A4-PDF met markers voor kap `kap`, rijen rij_van t/m rij_tot en de gegeven vakken.

    Onder elke marker staat de leesbare codering. Geeft de lijst met gegenereerde markers terug.
    """
    vakken = vakken or list(range(1, kas["vakken_per_rij"] + 1))
    posities = []
    for rij in range(rij_van, rij_tot + 1):
        for vak in vakken:
            mid = id_voor_positie(kap, rij, vak, kas)
            posities.append({"marker_id": mid, "kap": kap, "rij": rij, "vak": vak, "code": maak_code(kap, rij, vak)})
    if not posities:
        raise ValueError("Geen posities geselecteerd voor de markers.")

    uitvoerpad = Path(uitvoerpad)
    uitvoerpad.parent.mkdir(parents=True, exist_ok=True)
    pagina_b, pagina_h = A4
    kolommen, rijen_per_pagina = 3, 4
    cel_b, cel_h = pagina_b / kolommen, (pagina_h - 20 * mm) / rijen_per_pagina
    marker_mm = 48 * mm

    c = canvas.Canvas(str(uitvoerpad), pagesize=A4)
    c.setTitle("KasScan positiemarkers")
    for i, p in enumerate(posities):
        if i % (kolommen * rijen_per_pagina) == 0:
            if i:
                c.showPage()
            c.setFont("Helvetica-Bold", 11)
            c.drawString(12 * mm, pagina_h - 12 * mm, f"KasScan positiemarkers – kap {kap}, rijen {rij_van} t/m {rij_tot}")
            c.setFont("Helvetica", 8)
            c.drawString(12 * mm, pagina_h - 16 * mm, "Print op 100% (niet passend maken). Hang de marker op ooghoogte aan het begin van het vak.")
        idx = i % (kolommen * rijen_per_pagina)
        kol, rij_pos = idx % kolommen, idx // kolommen
        x0 = kol * cel_b
        y_top = pagina_h - 20 * mm - rij_pos * cel_h
        buf = io.BytesIO()
        marker_afbeelding(p["marker_id"]).save(buf, format="PNG")
        buf.seek(0)
        mx = x0 + (cel_b - marker_mm) / 2
        my = y_top - 6 * mm - marker_mm
        c.drawImage(ImageReader(buf), mx, my, marker_mm, marker_mm)
        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString(x0 + cel_b / 2, my - 7 * mm, p["code"])
        c.setFont("Helvetica", 7)
        c.drawCentredString(x0 + cel_b / 2, my - 11 * mm, f"marker-id {p['marker_id']} · KasScan")
        # Sniplijn
        c.setDash(2, 3)
        c.setLineWidth(0.3)
        c.rect(x0 + 3 * mm, y_top - cel_h + 2 * mm, cel_b - 6 * mm, cel_h - 4 * mm)
        c.setDash()
    c.save()
    return posities


def schrijf_koppeling(kas: dict, posities: list[dict], data_map: Path) -> Path:
    """Bewaar de gebruikte id->code-koppeling als flat file (referentie voor de teler)."""
    pad = Path(data_map) / "markers" / "markers.json"
    pad.parent.mkdir(parents=True, exist_ok=True)
    bestaand: dict[str, dict] = {}
    if pad.exists():
        try:
            bestaand = json.loads(pad.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            bestaand = {}
    for p in posities:
        bestaand[str(p["marker_id"])] = {"code": p["code"], "kap": p["kap"], "rij": p["rij"], "vak": p["vak"]}
    pad.write_text(json.dumps(bestaand, ensure_ascii=False, indent=2), encoding="utf-8")
    return pad
