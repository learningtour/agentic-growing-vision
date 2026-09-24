"""Positiebepaling: EXIF-GPS, positiemarkers (ArUco/QR) en de kasplattegrond (kap, rij, vak).

De marker is de precieze referentie; GPS is grof (enkele meters) en dient als terugval.
Een handmatig opgegeven positie wint altijd.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pillow_heif
from PIL import Image, UnidentifiedImageError

from kasscan import markers

pillow_heif.register_heif_opener()
log = logging.getLogger("kasscan.positie")

EXIF_IFD = 0x8769
GPS_IFD = 0x8825
TAG_DATUM_ORIGINEEL = 36867
TAG_DATUM = 306
TAG_MAKE = 271
TAG_MODEL = 272


def _naar_graden(waarde, ref: str | None) -> float | None:
    """EXIF-graden/minuten/seconden -> decimale graden."""
    try:
        d, m, s = (float(x) for x in waarde)
    except (TypeError, ValueError):
        return None
    graden = d + m / 60.0 + s / 3600.0
    if ref and str(ref).upper() in ("S", "W"):
        graden = -graden
    return round(graden, 6)


def lees_exif(pad: str | Path) -> dict:
    """Lees datum, camera en GPS uit de EXIF van een foto. Ontbrekende gegevens geven None."""
    uit = {"datum_opname": None, "camera": None, "gps": None, "exif_aanwezig": False}
    try:
        with Image.open(pad) as img:
            exif = img.getexif()
    except (UnidentifiedImageError, OSError, ValueError):
        return uit
    if not exif:
        return uit
    uit["exif_aanwezig"] = True
    make, model = exif.get(TAG_MAKE), exif.get(TAG_MODEL)
    if make or model:
        uit["camera"] = " ".join(str(x).strip() for x in (make, model) if x)
    try:
        sub = exif.get_ifd(EXIF_IFD)
    except Exception:  # noqa: BLE001 - kapotte IFD's negeren
        sub = {}
    ruw = sub.get(TAG_DATUM_ORIGINEEL) or exif.get(TAG_DATUM)
    if ruw:
        try:
            uit["datum_opname"] = datetime.strptime(str(ruw).strip("\x00 "), "%Y:%m:%d %H:%M:%S").isoformat()
        except ValueError:
            uit["datum_opname"] = None
    try:
        gps = exif.get_ifd(GPS_IFD)
    except Exception:  # noqa: BLE001
        gps = {}
    if gps and 2 in gps and 4 in gps:
        lat = _naar_graden(gps.get(2), gps.get(1))
        lon = _naar_graden(gps.get(4), gps.get(3))
        if lat is not None and lon is not None:
            uit["gps"] = {"lat": lat, "lon": lon}
    return uit


def herken_markers(bgr: np.ndarray, kas: dict) -> list[dict]:
    """Herken alle ArUco-markers (en QR-codes met een positiecode) in een beeld."""
    gevonden: list[dict] = []
    grijs = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    detector = cv2.aruco.ArucoDetector(markers.aruco_dictionary(), cv2.aruco.DetectorParameters())
    hoeken, ids, _ = detector.detectMarkers(grijs)
    if ids is not None:
        for hoek, mid in zip(hoeken, ids.flatten().tolist()):
            pos = markers.positie_voor_id(int(mid), kas)
            if pos is None:
                log.info("ArUco-marker %s herkend maar niet in de kasplattegrond", mid)
                continue
            gevonden.append({"type": "aruco", "marker_id": int(mid), **pos, "hoeken": np.round(hoek[0], 1).tolist()})
    # QR-terugval: een QR met tekst 'KAPx-RIJy-VAKz'
    try:
        tekst, punten, _ = cv2.QRCodeDetector().detectAndDecode(grijs)
    except cv2.error:
        tekst, punten = "", None
    if tekst:
        pos = markers.parse_code(tekst)
        if pos:
            gevonden.append({"type": "qr", "marker_id": None, **pos, "code": markers.maak_code(**pos), "hoeken": np.round(punten[0], 1).tolist() if punten is not None else []})
    return gevonden


def gps_naar_plattegrond(lat: float, lon: float, kas: dict) -> dict:
    """Grove omzetting van GPS naar kap/rij/vak via een lokaal vlak rond de kasoorsprong."""
    lat0, lon0 = kas["oorsprong_lat"], kas["oorsprong_lon"]
    dx = (lon - lon0) * 111_320.0 * math.cos(math.radians(lat0))  # oost
    dy = (lat - lat0) * 110_540.0  # noord
    hoek = math.radians(kas.get("richting_graden", 0.0))
    # Draai naar het kasstelsel: y langs de rijen (kompasrichting), x dwars daarop
    y = dy * math.cos(hoek) + dx * math.sin(hoek)
    x = dx * math.cos(hoek) - dy * math.sin(hoek)
    kap = int(x // kas["kap_breedte_m"]) + 1
    rij = int((x % kas["kap_breedte_m"]) // kas["rij_afstand_m"]) + 1
    vak = int(y // kas["vak_lengte_m"]) + 1
    binnen = 1 <= kap <= kas["aantal_kappen"] and 1 <= rij <= kas["rijen_per_kap"] and 1 <= vak <= kas["vakken_per_rij"]
    uit = {"x_m": round(x, 1), "y_m": round(y, 1), "binnen_plattegrond": binnen}
    if binnen:
        uit.update({"kap": kap, "rij": rij, "vak": vak, "code": markers.maak_code(kap, rij, vak)})
    return uit


def bepaal_positie(exif: dict, gevonden_markers: list[dict], handmatig: str | None, kas: dict) -> dict:
    """Combineer handmatige invoer, marker en GPS tot één positie met bron en melding."""
    positie: dict = {"code": None, "kap": None, "rij": None, "vak": None, "bron": "onbekend", "gps": exif.get("gps"), "markers": gevonden_markers, "melding": ""}
    meldingen = []
    if handmatig:
        pos = markers.parse_code(handmatig)
        if pos:
            positie.update(pos)
            positie["code"] = markers.maak_code(**pos)
            positie["bron"] = "handmatig"
        else:
            meldingen.append(f"De handmatige positie '{handmatig}' is geen geldige code (verwacht bijv. KAP2-RIJ14-VAK3).")
    if positie["bron"] == "onbekend" and gevonden_markers:
        m = gevonden_markers[0]
        positie.update({"code": m["code"], "kap": m["kap"], "rij": m["rij"], "vak": m["vak"], "bron": "marker"})
        if len(gevonden_markers) > 1:
            meldingen.append(f"{len(gevonden_markers)} markers herkend; de eerste ({m['code']}) is gebruikt.")
    elif not gevonden_markers:
        meldingen.append("Geen positiemarker herkend in het beeld.")
    if exif.get("gps"):
        schatting = gps_naar_plattegrond(exif["gps"]["lat"], exif["gps"]["lon"], kas)
        positie["gps_plattegrond"] = schatting
        if positie["bron"] == "onbekend":
            if schatting["binnen_plattegrond"]:
                positie.update({"code": schatting["code"], "kap": schatting["kap"], "rij": schatting["rij"], "vak": schatting["vak"], "bron": "gps"})
                meldingen.append("Positie grof bepaald uit EXIF-GPS (nauwkeurigheid enkele meters).")
            else:
                meldingen.append("De EXIF-GPS-locatie valt buiten de kasplattegrond.")
    else:
        meldingen.append("Geen GPS-gegevens in de EXIF van dit beeld.")
    if positie["bron"] == "onbekend":
        meldingen.append("Positie onbekend: geef de positie handmatig op of fotografeer met een marker in beeld.")
    positie["melding"] = " ".join(meldingen)
    return positie
