"""Genereer de synthetische testset voor de gauntlet in /testdata.

De beelden zijn kunstmatig (getekende bladeren, vruchten en vlekken) maar bevatten de kenmerken die
de feature-extractie meet. Voor validatie met echte kasfoto's: zie GAUNTLET_LOG.md.

Gebruik: python testdata/maak_testset.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import piexif
import pillow_heif
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kasscan import markers  # noqa: E402
from kasscan.config import KAS  # noqa: E402
from kasscan.positie import gps_naar_plattegrond  # noqa: E402

pillow_heif.register_heif_opener()
MAP = Path(__file__).resolve().parent
RNG = np.random.default_rng(2026)
B, H = 800, 600


def achtergrond(soort: str = "substraat") -> np.ndarray:
    """Kasachtergrond: substraatmat/grond of lichte kasvloer, met ruis."""
    if soort == "vloer":
        basis = np.array([215, 218, 220], np.float32)
    else:
        basis = np.array([60, 75, 95], np.float32)  # BGR: bruinachtig substraat
    img = np.tile(basis, (H, B, 1))
    img += RNG.normal(0, 8, img.shape)
    # Lichtgradiënt van boven
    grad = np.linspace(1.08, 0.92, H, dtype=np.float32)[:, None, None]
    return np.clip(img * grad, 0, 255).astype(np.uint8)


def blad(img, middelpunt, assen, hoek, kleur, gekarteld=False):
    """Teken één blad als ellips (optioneel gekarteld) met een nerf."""
    cx, cy = middelpunt
    a, b = assen
    if gekarteld:
        punten = []
        for t in np.linspace(0, 2 * math.pi, 72, endpoint=False):
            r_mod = 1.0 + 0.12 * math.sin(9 * t)
            x = a * r_mod * math.cos(t)
            y = b * r_mod * math.sin(t)
            xr = x * math.cos(math.radians(hoek)) - y * math.sin(math.radians(hoek))
            yr = x * math.sin(math.radians(hoek)) + y * math.cos(math.radians(hoek))
            punten.append([int(cx + xr), int(cy + yr)])
        cv2.fillPoly(img, [np.array(punten, np.int32)], kleur)
    else:
        cv2.ellipse(img, (int(cx), int(cy)), (int(a), int(b)), hoek, 0, 360, kleur, -1)
    # Nerf
    dx, dy = a * math.cos(math.radians(hoek)), a * math.sin(math.radians(hoek))
    donker = tuple(int(c * 0.75) for c in kleur)
    cv2.line(img, (int(cx - dx), int(cy - dy)), (int(cx + dx), int(cy + dy)), donker, 2)


def plant(img, middelpunt, schaal=1.0, aantal_bladeren=9, tint="normaal", gekarteld=False, breed=False):
    """Teken een plant als rozet van bladeren rond een middelpunt."""
    cx, cy = middelpunt
    kleuren = {
        "normaal": [(40, 150, 45), (35, 135, 40), (50, 165, 60)],
        "fris": [(60, 190, 70), (70, 200, 90), (55, 175, 65)],
        "donker": [(30, 110, 35), (25, 95, 30), (35, 120, 40)],
        "grijzig": [(70, 120, 75), (65, 110, 70), (80, 130, 85)],
        "bleek": [(90, 190, 130), (100, 200, 140), (85, 180, 120)],
    }[tint]
    for i in range(aantal_bladeren):
        hoek = i * (360 / aantal_bladeren) + RNG.uniform(-12, 12)
        afstand = RNG.uniform(40, 110) * schaal
        px = cx + afstand * math.cos(math.radians(hoek))
        py = cy + afstand * math.sin(math.radians(hoek))
        a = RNG.uniform(60, 95) * schaal
        b = RNG.uniform(28, 45) * schaal * (1.6 if breed else 1.0)
        blad(img, (px, py), (a, b), hoek, kleuren[i % len(kleuren)], gekarteld)
    for i in range(max(3, aantal_bladeren // 3)):
        hoek = RNG.uniform(0, 360)
        px = cx + RNG.uniform(0, 30) * schaal * math.cos(math.radians(hoek))
        py = cy + RNG.uniform(0, 30) * schaal * math.sin(math.radians(hoek))
        blad(img, (px, py), (45 * schaal, 22 * schaal), hoek, kleuren[(i + 1) % len(kleuren)], gekarteld)


def vlekken(img, middelpunt, straal, aantal, kleur, grootte=(4, 9)):
    """Kleine ronde vlekken (geel, bruin of wit) op het blad rond het middelpunt."""
    cx, cy = middelpunt
    for _ in range(aantal):
        hoek = RNG.uniform(0, 2 * math.pi)
        r = RNG.uniform(10, straal)
        x, y = int(cx + r * math.cos(hoek)), int(cy + r * math.sin(hoek))
        # alleen op groen blad tekenen
        b, g, rr = img[min(max(y, 0), H - 1), min(max(x, 0), B - 1)]
        if g > rr and g > b:
            cv2.circle(img, (x, y), int(RNG.uniform(*grootte)), kleur, -1)


def vruchten(img, middelpunt, aantal, kleur, vorm="rond", grootte=22):
    cx, cy = middelpunt
    for _ in range(aantal):
        hoek = RNG.uniform(0, 2 * math.pi)
        r = RNG.uniform(40, 120)
        x, y = int(cx + r * math.cos(hoek)), int(cy + r * math.sin(hoek))
        if vorm == "rond":
            cv2.circle(img, (x, y), grootte, kleur, -1)
            cv2.circle(img, (x - grootte // 3, y - grootte // 3), grootte // 4, tuple(min(255, c + 60) for c in kleur), -1)
        elif vorm == "langwerpig":
            cv2.ellipse(img, (x, y), (grootte * 2, grootte // 2), RNG.uniform(0, 180), 0, 360, kleur, -1)
        elif vorm == "hoekig":
            pts = np.array([[x - grootte, y - grootte], [x + grootte, y - grootte + 6], [x + grootte - 4, y + grootte], [x - grootte + 4, y + grootte - 6]], np.int32)
            cv2.fillPoly(img, [pts], kleur)


def bloem(img, middelpunt, kleur, straal=38):
    """Gerbera-achtige bloem: kroon van bloemblaadjes met donker hart."""
    cx, cy = middelpunt
    for t in np.linspace(0, 2 * math.pi, 24, endpoint=False):
        x, y = int(cx + straal * 0.7 * math.cos(t)), int(cy + straal * 0.7 * math.sin(t))
        cv2.ellipse(img, (x, y), (int(straal * 0.5), int(straal * 0.16)), math.degrees(t), 0, 360, kleur, -1)
    cv2.circle(img, (int(cx), int(cy)), int(straal * 0.3), (30, 40, 60), -1)


def ruis(img, sterkte=6):
    uit = img.astype(np.float32) + RNG.normal(0, sterkte, img.shape)
    return np.clip(uit, 0, 255).astype(np.uint8)


def dms(waarde: float):
    waarde = abs(waarde)
    d = int(waarde)
    m = int((waarde - d) * 60)
    s = round(((waarde - d) * 60 - m) * 60 * 10000)
    return ((d, 1), (m, 1), (s, 10000))


def exif_bytes(datum: str | None, gps: tuple[float, float] | None) -> bytes:
    exif = {"0th": {piexif.ImageIFD.Make: b"KasScan", piexif.ImageIFD.Model: b"Testcamera"}, "Exif": {}, "GPS": {}}
    if datum:
        exif["Exif"][piexif.ExifIFD.DateTimeOriginal] = datum.encode()
        exif["0th"][piexif.ImageIFD.DateTime] = datum.encode()
    if gps:
        lat, lon = gps
        exif["GPS"] = {
            piexif.GPSIFD.GPSLatitudeRef: b"N" if lat >= 0 else b"S",
            piexif.GPSIFD.GPSLatitude: dms(lat),
            piexif.GPSIFD.GPSLongitudeRef: b"E" if lon >= 0 else b"W",
            piexif.GPSIFD.GPSLongitude: dms(lon),
        }
    return piexif.dump(exif)


def gps_voor_positie(kap: int, rij: int, vak: int) -> tuple[float, float]:
    """Inverse van gps_naar_plattegrond: coördinaten in het midden van kap/rij/vak (richting 0°)."""
    x = (kap - 1) * KAS["kap_breedte_m"] + (rij - 0.5) * KAS["rij_afstand_m"]
    y = (vak - 0.5) * KAS["vak_lengte_m"]
    lat = KAS["oorsprong_lat"] + y / 110_540.0
    lon = KAS["oorsprong_lon"] + x / (111_320.0 * math.cos(math.radians(KAS["oorsprong_lat"])))
    lat, lon = round(lat, 6), round(lon, 6)
    controle = gps_naar_plattegrond(lat, lon, KAS)
    assert controle.get("code") == markers.maak_code(kap, rij, vak), controle
    return lat, lon


def bewaar_jpg(img_bgr, naam, datum=None, gps=None, exif=True):
    pil = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    pad = MAP / naam
    if exif:
        pil.save(pad, "JPEG", quality=92, exif=exif_bytes(datum, gps))
    else:
        pil.save(pad, "JPEG", quality=92)
    return pad


def maak_video(naam: str, seconden: int, fps: int, fourcc: str):
    pad = MAP / naam
    schrijver = cv2.VideoWriter(str(pad), cv2.VideoWriter_fourcc(*fourcc), fps, (B, H))
    assert schrijver.isOpened(), f"VideoWriter kon {naam} niet openen"
    scene = achtergrond()
    scene_breed = np.concatenate([scene, achtergrond(), achtergrond()], axis=1)
    for i, cx in enumerate((300, 900, 1500, 2000)):
        plant(scene_breed, (cx, 320), schaal=1.0 + 0.15 * i, aantal_bladeren=8 + i, tint=["normaal", "fris", "donker", "normaal"][i], gekarteld=(i % 2 == 0))
        if i == 1:
            vlekken(scene_breed, (cx, 320), 120, 25, (40, 200, 230))
        if i == 3:
            vruchten(scene_breed, (cx, 320), 3, (40, 40, 210))
    totaal = seconden * fps
    for f in range(totaal):
        x0 = int((scene_breed.shape[1] - B) * f / max(totaal - 1, 1))
        frame = ruis(scene_breed[:, x0:x0 + B].copy(), 4)
        schrijver.write(frame)
    schrijver.release()
    return pad


def maak_testset() -> dict:
    MAP.mkdir(exist_ok=True)
    verwacht: dict = {"bestanden": {}, "gps": {}, "marker": {}}

    # 1-3. Tomaat A: groeireeks van drie dagen met EXIF-GPS (kap 1, rij 3, vak 2)
    gps_a = gps_voor_positie(1, 3, 2)
    verwacht["gps"]["tomaat_gezond_dag1.jpg"] = {"lat": gps_a[0], "lon": gps_a[1], "code": "KAP1-RIJ3-VAK2"}
    for dag, (schaal, datum) in enumerate([(0.75, "2026:09:01 09:30:00"), (0.95, "2026:09:08 09:30:00"), (1.15, "2026:09:15 09:30:00")], start=1):
        img = achtergrond()
        plant(img, (400, 300), schaal=schaal, aantal_bladeren=10, tint="normaal", gekarteld=True)
        if dag == 3:
            vruchten(img, (400, 300), 4, (35, 35, 215))
        bewaar_jpg(ruis(img), f"tomaat_gezond_dag{dag}.jpg", datum, gps_a)
        verwacht["bestanden"][f"tomaat_gezond_dag{dag}.jpg"] = {"type": "foto", "exif": True, "gps": True, "datum": datum}

    # 4. Tomaat met gele vlekken (gebrek/schimmel), GPS kap 1 rij 5 vak 1
    gps_b = gps_voor_positie(1, 5, 1)
    img = achtergrond()
    plant(img, (400, 310), schaal=1.05, aantal_bladeren=10, tint="bleek", gekarteld=True)
    vlekken(img, (400, 310), 150, 40, (40, 210, 235), (5, 12))
    vruchten(img, (400, 310), 2, (40, 60, 215))
    bewaar_jpg(ruis(img), "tomaat_gele_vlekken.jpg", "2026:09:10 14:05:00", gps_b)
    verwacht["bestanden"]["tomaat_gele_vlekken.jpg"] = {"type": "foto", "exif": True, "gps": True}

    # 5. Komkommer met witte meeldauwvlekken als PNG (PNG heeft geen EXIF)
    img = achtergrond("vloer")
    plant(img, (400, 300), schaal=1.2, aantal_bladeren=9, tint="fris", breed=True)
    vruchten(img, (400, 300), 2, (35, 110, 30), vorm="langwerpig", grootte=30)
    vlekken(img, (400, 300), 170, 45, (235, 240, 245), (4, 11))
    Image.fromarray(cv2.cvtColor(ruis(img), cv2.COLOR_BGR2RGB)).save(MAP / "komkommer_meeldauw.png")
    verwacht["bestanden"]["komkommer_meeldauw.png"] = {"type": "foto", "exif": False, "gps": False}

    # 6. Paprika met bruine necrose, EXIF met datum maar zonder GPS
    img = achtergrond()
    plant(img, (400, 300), schaal=1.0, aantal_bladeren=9, tint="donker")
    vruchten(img, (400, 300), 3, (30, 30, 200), vorm="hoekig", grootte=26)
    vlekken(img, (400, 300), 150, 30, (25, 45, 85), (6, 14))
    bewaar_jpg(ruis(img), "paprika_bruine_necrose.jpg", "2026:09:12 11:20:00", None)
    verwacht["bestanden"]["paprika_bruine_necrose.jpg"] = {"type": "foto", "exif": True, "gps": False}

    # 7. Aubergine: kleine plant (groeiachterstand) met paarse vrucht, HEIC met EXIF
    img = achtergrond()
    plant(img, (400, 330), schaal=0.55, aantal_bladeren=7, tint="grijzig")
    vruchten(img, (400, 330), 1, (90, 20, 70), vorm="langwerpig", grootte=22)
    pil = Image.fromarray(cv2.cvtColor(ruis(img), cv2.COLOR_BGR2RGB))
    pil.save(MAP / "aubergine_klein.heic", format="HEIF", quality=90, exif=exif_bytes("2026:09:13 08:45:00", gps_voor_positie(3, 8, 4)))
    verwacht["bestanden"]["aubergine_klein.heic"] = {"type": "foto", "exif": True, "gps": True}
    verwacht["gps"]["aubergine_klein.heic"] = {"code": "KAP3-RIJ8-VAK4"}

    # 8. Gerbera met roze bloemen
    img = achtergrond("vloer")
    plant(img, (400, 330), schaal=0.9, aantal_bladeren=8, tint="normaal", gekarteld=True)
    for mp in ((330, 250), (470, 240), (400, 360)):
        bloem(img, mp, (150, 60, 235))
    bewaar_jpg(ruis(img), "gerbera_bloem.jpg", "2026:09:14 10:10:00", gps_voor_positie(2, 2, 5))
    verwacht["bestanden"]["gerbera_bloem.jpg"] = {"type": "foto", "exif": True, "gps": True}

    # 9. Plant met positiemarker KAP2-RIJ14-VAK3 in beeld (geen GPS)
    kap, rij, vak = 2, 14, 3
    marker_id = markers.id_voor_positie(kap, rij, vak, KAS)
    img = achtergrond()
    plant(img, (330, 320), schaal=1.0, aantal_bladeren=9, tint="normaal", gekarteld=True)
    m = np.array(markers.marker_afbeelding(marker_id, pixels=150, rand=20))
    mh, mw = m.shape
    y0, x0 = 40, B - mw - 40
    img[y0:y0 + mh, x0:x0 + mw] = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)
    cv2.putText(img, markers.maak_code(kap, rij, vak), (x0, y0 + mh + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    bewaar_jpg(ruis(img, 3), "plant_met_marker.jpg", "2026:09:16 15:00:00", None)
    verwacht["bestanden"]["plant_met_marker.jpg"] = {"type": "foto", "exif": True, "gps": False, "marker": True}
    verwacht["marker"] = {"bestand": "plant_met_marker.jpg", "code": markers.maak_code(kap, rij, vak), "marker_id": marker_id}

    # 10. Foto zonder EXIF (en zonder marker)
    img = achtergrond()
    plant(img, (400, 300), schaal=1.0, aantal_bladeren=9, tint="fris")
    bewaar_jpg(ruis(img), "zonder_exif.jpg", exif=False)
    verwacht["bestanden"]["zonder_exif.jpg"] = {"type": "foto", "exif": False, "gps": False}

    # 11. Corrupt bestand (JPEG-header gevolgd door willekeurige bytes)
    (MAP / "corrupt.jpg").write_bytes(b"\xff\xd8\xff\xe0" + RNG.integers(0, 256, 4000, dtype=np.uint8).tobytes())
    verwacht["bestanden"]["corrupt.jpg"] = {"type": "corrupt"}

    # 12-13. Video's: kasrondgang (mp4, 4 s) en korte mov (2 s)
    maak_video("kasrondgang.mp4", seconden=4, fps=10, fourcc="mp4v")
    verwacht["bestanden"]["kasrondgang.mp4"] = {"type": "video", "seconden": 4, "verwachte_frames": 4}
    maak_video("kasrondgang_kort.mov", seconden=2, fps=10, fourcc="mp4v")
    verwacht["bestanden"]["kasrondgang_kort.mov"] = {"type": "video", "seconden": 2, "verwachte_frames": 2}

    (MAP / "verwacht.json").write_text(json.dumps(verwacht, ensure_ascii=False, indent=2), encoding="utf-8")
    return verwacht


if __name__ == "__main__":
    v = maak_testset()
    print(f"Testset gemaakt in {MAP}: {len(v['bestanden'])} bestanden")
    for naam in v["bestanden"]:
        print(" -", naam, (MAP / naam).stat().st_size, "bytes")
