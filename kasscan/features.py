"""Feature-extractie: vertaalt een beeld naar een JSON-state.

Hier gebeurt géén AI. OpenCV en Pillow berekenen per beeld kleurstatistieken per zone,
verkleuringen en vlekken, bladvorm- en textuurkenmerken en vrucht-/bloemkenmerken.
De uitkomst is een compact, JSON-serialiseerbaar woordenboek dat naar Jev gaat.
"""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
import pillow_heif
from PIL import Image, ImageOps, UnidentifiedImageError

pillow_heif.register_heif_opener()

MAX_ZIJDE = 640           # beelden worden verkleind tot deze langste zijde
MIN_VLEK_AANDEEL = 0.0004  # minimale oppervlakte van een vlek (aandeel van het beeld)
ZONES = 3                  # raster van ZONES x ZONES


class BeeldFout(Exception):
    """Het bestand kon niet als afbeelding worden gelezen (corrupt of onbekend formaat)."""


def laad_beeld(pad: str | Path) -> np.ndarray:
    """Lees een afbeelding (jpg/png/heic) in als BGR-array, met EXIF-oriëntatie toegepast."""
    pad = Path(pad)
    try:
        with Image.open(pad) as img:
            img = ImageOps.exif_transpose(img)
            rgb = np.asarray(img.convert("RGB"))
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as fout:
        raise BeeldFout(f"Het bestand '{pad.name}' kon niet als afbeelding worden gelezen ({type(fout).__name__}).") from fout
    if rgb.size == 0:
        raise BeeldFout(f"Het bestand '{pad.name}' bevat geen beeldgegevens.")
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _verklein(bgr: np.ndarray) -> np.ndarray:
    h, w = bgr.shape[:2]
    schaal = MAX_ZIJDE / max(h, w)
    if schaal < 1.0:
        bgr = cv2.resize(bgr, (int(w * schaal), int(h * schaal)), interpolation=cv2.INTER_AREA)
    return bgr


def _kleurmaskers(hsv: np.ndarray) -> dict[str, np.ndarray]:
    """Kleurklassen in HSV (OpenCV: H 0-179). Elk masker is een booleaans array."""
    h, s, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    m = {
        "groen": (h >= 30) & (h <= 90) & (s >= 50) & (v >= 40),
        "geel": (h >= 18) & (h < 30) & (s >= 70) & (v >= 120),
        "oranje": (h >= 8) & (h < 18) & (s >= 100) & (v >= 120),
        "rood": ((h < 8) | (h >= 165)) & (s >= 100) & (v >= 80),
        "roze": (h >= 140) & (h < 165) & (s >= 60) & (v >= 120),
        "paars": (h >= 115) & (h < 140) & (s >= 50) & (v >= 40),
        "bruin": (h >= 5) & (h <= 25) & (s >= 40) & (v >= 40) & (v < 140),
        "wit_grijs": (s < 40) & (v >= 170),
        "donker": v < 40,
    }
    return m


def _aandeel(masker: np.ndarray, noemer: int | None = None) -> float:
    n = masker.size if noemer is None else max(noemer, 1)
    return round(float(masker.sum()) / n, 4)


def _componenten(masker: np.ndarray, min_opp: int) -> list[dict]:
    """Verbonden componenten (vlekken/blobs) met oppervlakte, rondheid en langwerpigheid."""
    aantal, labels, stats, _ = cv2.connectedComponentsWithStats(masker.astype(np.uint8), connectivity=8)
    uit = []
    for i in range(1, aantal):
        opp = int(stats[i, cv2.CC_STAT_AREA])
        if opp < min_opp:
            continue
        b, hh = int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT])
        blob = (labels == i).astype(np.uint8)
        contouren, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        rondheid = 0.0
        if contouren:
            c = max(contouren, key=cv2.contourArea)
            omtrek = cv2.arcLength(c, True)
            if omtrek > 0:
                rondheid = min(1.0, 4 * math.pi * cv2.contourArea(c) / (omtrek * omtrek))
        langwerpig = round(max(b, hh) / max(min(b, hh), 1), 2)
        uit.append({"opp": opp, "rondheid": round(float(rondheid), 3), "langwerpigheid": langwerpig})
    return uit


def _blob_samenvatting(blobs: list[dict], beeld_opp: int) -> dict:
    if not blobs:
        return {"aantal": 0, "opp_aandeel": 0.0, "gem_rondheid": 0.0, "gem_langwerpigheid": 0.0, "grootste_aandeel": 0.0}
    tot = sum(b["opp"] for b in blobs)
    return {
        "aantal": len(blobs),
        "opp_aandeel": round(tot / beeld_opp, 4),
        "gem_rondheid": round(sum(b["rondheid"] for b in blobs) / len(blobs), 3),
        "gem_langwerpigheid": round(sum(b["langwerpigheid"] for b in blobs) / len(blobs), 2),
        "grootste_aandeel": round(max(b["opp"] for b in blobs) / beeld_opp, 4),
    }


def _bladgebied(plant_masker: np.ndarray) -> np.ndarray:
    """Plantmasker met gesloten gaten: kleine niet-groene plekken binnen het blad horen bij het bladgebied."""
    masker = plant_masker.astype(np.uint8)
    kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))
    gesloten = cv2.morphologyEx(masker, cv2.MORPH_CLOSE, kern)
    # Gaten vullen: alles wat niet vanaf de beeldrand bereikbaar is, hoort bij het blad
    h, w = gesloten.shape
    vul = gesloten.copy()
    rand = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(vul, rand, (0, 0), 1)
    for punt in ((w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if vul[punt[1], punt[0]] == 0:
            cv2.floodFill(vul, rand, punt, 1)
    gaten = (vul == 0)
    return (gesloten.astype(bool) | gaten)


def _vormkenmerken(plant_masker: np.ndarray) -> dict:
    """Bladvorm: contouren van het plantmasker (soliditeit, extent, aspect, aantal blobs)."""
    masker = plant_masker.astype(np.uint8)
    kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    masker = cv2.morphologyEx(masker, cv2.MORPH_OPEN, kern)
    contouren, _ = cv2.findContours(masker, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    beeld_opp = masker.size
    contouren = [c for c in contouren if cv2.contourArea(c) >= 0.002 * beeld_opp]
    if not contouren:
        return {"aantal_bladsegmenten": 0, "gem_soliditeit": 0.0, "gem_extent": 0.0, "gem_aspect": 0.0, "gem_kartelindex": 0.0}
    contouren.sort(key=cv2.contourArea, reverse=True)
    sol, ext, asp, kart = [], [], [], []
    for c in contouren[:8]:
        opp = cv2.contourArea(c)
        hull = cv2.convexHull(c)
        hull_opp = max(cv2.contourArea(hull), 1.0)
        x, y, b, h = cv2.boundingRect(c)
        sol.append(opp / hull_opp)
        ext.append(opp / max(b * h, 1))
        asp.append(max(b, h) / max(min(b, h), 1))
        # kartelindex: omtrek t.o.v. omtrek van de omhullende (hoger = grilliger/gekartelder blad)
        kart.append(cv2.arcLength(c, True) / max(cv2.arcLength(hull, True), 1.0))
    return {
        "aantal_bladsegmenten": len(contouren),
        "gem_soliditeit": round(float(np.mean(sol)), 3),
        "gem_extent": round(float(np.mean(ext)), 3),
        "gem_aspect": round(float(np.mean(asp)), 2),
        "gem_kartelindex": round(float(np.mean(kart)), 3),
    }


def _textuur(grijs: np.ndarray, plant_masker: np.ndarray) -> dict:
    """Textuur binnen de plant: Laplace-variantie, lokale spreiding en randdichtheid."""
    if plant_masker.sum() < 50:
        return {"laplace_variantie": 0.0, "lokale_spreiding": 0.0, "randdichtheid": 0.0}
    lap = cv2.Laplacian(grijs, cv2.CV_64F)
    m = plant_masker
    lap_var = float(lap[m].var())
    g = grijs.astype(np.float32)
    gem = cv2.blur(g, (7, 7))
    kw = cv2.blur(g * g, (7, 7))
    lokale_std = np.sqrt(np.maximum(kw - gem * gem, 0))
    randen = cv2.Canny(grijs, 60, 160) > 0
    return {
        "laplace_variantie": round(lap_var, 1),
        "lokale_spreiding": round(float(lokale_std[m].mean()), 2),
        "randdichtheid": round(float(randen[m].mean()), 4),
    }


def _zone_statistieken(hsv: np.ndarray, maskers: dict[str, np.ndarray]) -> list[dict]:
    """Kleurstatistieken per zone (raster ZONES x ZONES, links-boven naar rechts-onder)."""
    hoogte, breedte = hsv.shape[:2]
    zones = []
    for r in range(ZONES):
        for k in range(ZONES):
            y0, y1 = r * hoogte // ZONES, (r + 1) * hoogte // ZONES
            x0, x1 = k * breedte // ZONES, (k + 1) * breedte // ZONES
            deel = hsv[y0:y1, x0:x1]
            n = deel.shape[0] * deel.shape[1]
            zones.append(
                {
                    "zone": f"rij{r + 1}_kolom{k + 1}",
                    "groen": _aandeel(maskers["groen"][y0:y1, x0:x1], n),
                    "geel": _aandeel(maskers["geel"][y0:y1, x0:x1], n),
                    "bruin": _aandeel(maskers["bruin"][y0:y1, x0:x1], n),
                    "wit_grijs": _aandeel(maskers["wit_grijs"][y0:y1, x0:x1], n),
                    "gem_tint": round(float(deel[..., 0].mean()), 1),
                    "gem_verzadiging": round(float(deel[..., 1].mean()), 1),
                    "gem_helderheid": round(float(deel[..., 2].mean()), 1),
                }
            )
    return zones


def extraheer_features(bgr: np.ndarray) -> dict:
    """Bereken de feature-state van één beeld. Alleen meetbare kenmerken, geen interpretatie door AI."""
    bgr = _verklein(bgr)
    hoogte, breedte = bgr.shape[:2]
    beeld_opp = hoogte * breedte
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    grijs = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    maskers = _kleurmaskers(hsv)

    # Plantmasker: groen, morfologisch gesloten
    kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    plant = cv2.morphologyEx(maskers["groen"].astype(np.uint8), cv2.MORPH_CLOSE, kern).astype(bool)
    plant_opp = int(plant.sum())
    if plant_opp > 0:
        ys, xs = np.where(plant)
        bbox = {
            "x": round(float(xs.min()) / breedte, 3), "y": round(float(ys.min()) / hoogte, 3),
            "breedte": round(float(xs.max() - xs.min() + 1) / breedte, 3),
            "hoogte": round(float(ys.max() - ys.min() + 1) / hoogte, 3),
        }
    else:
        bbox = {"x": 0.0, "y": 0.0, "breedte": 0.0, "hoogte": 0.0}

    # Vlekken óp het blad: het bladgebied is het plantmasker met gesloten gaten (vlekken liggen
    # binnen het groen), zodat substraat of kasvloer rondom de plant niet meetelt als verkleuring.
    ruim = _bladgebied(plant)
    min_opp = max(int(MIN_VLEK_AANDEEL * beeld_opp), 6)
    vlekken = {}
    for naam in ("geel", "bruin", "wit_grijs"):
        blobs = _componenten(maskers[naam] & ruim, min_opp)
        s = _blob_samenvatting(blobs, max(plant_opp, 1))
        vlekken[naam] = {
            "aantal": s["aantal"], "aandeel_van_blad": min(s["opp_aandeel"], 1.0),
            "gem_rondheid": s["gem_rondheid"], "grootste_aandeel_van_blad": min(s["grootste_aandeel"], 1.0),
        }

    # Vrucht- en bloemkenmerken: gekleurde blobs buiten het groen
    vruchten = {}
    for naam in ("rood", "oranje", "paars", "roze"):
        blobs = _componenten(maskers[naam], max(int(0.001 * beeld_opp), 10))
        vruchten[naam] = _blob_samenvatting(blobs, beeld_opp)
    # Langwerpige donkergroene structuren (bijv. komkommervruchten)
    donkergroen = maskers["groen"] & (hsv[..., 2] < 110)
    langwerpig = [b for b in _componenten(donkergroen, max(int(0.002 * beeld_opp), 20)) if b["langwerpigheid"] >= 3.0]

    gem_plant_hsv = hsv[plant].mean(axis=0) if plant_opp else np.zeros(3)
    state = {
        "beeld": {"breedte_px": breedte, "hoogte_px": hoogte, "gem_helderheid": round(float(hsv[..., 2].mean()), 1)},
        "plant": {
            "bedekking": round(plant_opp / beeld_opp, 4),
            "bbox": bbox,
            "gem_tint": round(float(gem_plant_hsv[0]), 1),
            "gem_verzadiging": round(float(gem_plant_hsv[1]), 1),
            "gem_helderheid": round(float(gem_plant_hsv[2]), 1),
            "donkergroen_aandeel": round(float(donkergroen.sum()) / max(plant_opp, 1), 4),
        },
        "kleuren_totaal": {naam: _aandeel(m) for naam, m in maskers.items()},
        "kleuren_in_plant": {
            naam: _aandeel(maskers[naam] & ruim, max(int(ruim.sum()), 1)) for naam in ("groen", "geel", "bruin", "wit_grijs")
        },
        "zones": _zone_statistieken(hsv, maskers),
        "vlekken": vlekken,
        "vruchten_bloemen": vruchten,
        "langwerpige_donkergroene_structuren": {"aantal": len(langwerpig)},
        "bladvorm": _vormkenmerken(plant),
        "textuur": _textuur(grijs, plant),
    }
    state["samenvatting"] = maak_samenvatting(state)
    return state


def maak_samenvatting(state: dict) -> str:
    """Regelgebaseerde Nederlandse samenvatting van de meetwaarden (sjabloon, geen AI)."""
    p = state["plant"]
    v = state["vlekken"]
    vb = state["vruchten_bloemen"]
    delen = [f"Groene plantbedekking {p['bedekking'] * 100:.0f}% van het beeld."]
    for naam, label in (("geel", "gele"), ("bruin", "bruine"), ("wit_grijs", "witte/grijze")):
        if v[naam]["aantal"]:
            delen.append(f"{v[naam]['aantal']} {label} vlek(ken), {v[naam]['aandeel_van_blad'] * 100:.1f}% van het blad.")
    for naam in ("rood", "oranje", "paars", "roze"):
        if vb[naam]["aantal"]:
            delen.append(
                f"{vb[naam]['aantal']} {naam} object(en), rondheid {vb[naam]['gem_rondheid']:.2f}, "
                f"{vb[naam]['opp_aandeel'] * 100:.1f}% van het beeld."
            )
    if state["langwerpige_donkergroene_structuren"]["aantal"]:
        delen.append(f"{state['langwerpige_donkergroene_structuren']['aantal']} langwerpige donkergroene structuur/structuren.")
    if not any(v[n]["aantal"] for n in v):
        delen.append("Geen verkleuringen of vlekken gedetecteerd.")
    return " ".join(delen)


def vergelijk_groei(huidig: dict, eerder: dict | None, dagen: float | None) -> dict:
    """Groeimaat t.o.v. een eerder beeld van dezelfde plant (bedekking en hoogte van de bbox)."""
    if not eerder:
        return {"eerder_beeld_beschikbaar": False}
    b_nu, b_eerder = huidig["plant"]["bedekking"], eerder["plant"]["bedekking"]
    h_nu, h_eerder = huidig["plant"]["bbox"]["hoogte"], eerder["plant"]["bbox"]["hoogte"]
    return {
        "eerder_beeld_beschikbaar": True,
        "dagen_sinds_eerder_beeld": None if dagen is None else round(dagen, 1),
        "bedekking_eerder": b_eerder,
        "bedekking_nu": b_nu,
        "bedekking_verhouding": round(b_nu / b_eerder, 3) if b_eerder > 0 else None,
        "hoogte_verhouding": round(h_nu / h_eerder, 3) if h_eerder > 0 else None,
    }
