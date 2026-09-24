"""Inladen van foto's (jpg, png, heic) en video's (mp4, mov).

Foto's gaan direct in de wachtrij. Uit video's wordt 1 frame per seconde geëxtraheerd; elk frame
gaat als los beeld de analyseflow in. Corrupte of onbekende bestanden geven een nette melding.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import cv2
from werkzeug.utils import secure_filename

from kasscan.features import BeeldFout, laad_beeld

log = logging.getLogger("kasscan.inladen")


class InlaadFout(Exception):
    """Nette Nederlandse melding bij een bestand dat niet ingeladen kan worden."""


def bepaal_type(bestandsnaam: str, foto_ext: set[str], video_ext: set[str]) -> str | None:
    ext = Path(bestandsnaam).suffix.lower()
    if ext in foto_ext:
        return "foto"
    if ext in video_ext:
        return "video"
    return None


def wachtrij_map(data_map: Path) -> Path:
    return Path(data_map) / "wachtrij"


def _nu() -> str:
    # Microseconden zodat de volgorde van inladen (en dus van analyseren) altijd vastligt
    return datetime.now().isoformat(timespec="microseconds")


def _bewaar_item(data_map: Path, item: dict) -> dict:
    pad = wachtrij_map(data_map) / f"{item['item_id']}.json"
    pad.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    return item


def lijst_wachtrij(data_map: Path) -> list[dict]:
    items = []
    for pad in wachtrij_map(data_map).glob("*.json"):
        try:
            items.append(json.loads(pad.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    items.sort(key=lambda i: (i.get("toegevoegd") or "", i.get("video_tijd_s") or 0, i.get("item_id") or ""))
    return items


def laad_item(data_map: Path, item_id: str) -> dict | None:
    pad = wachtrij_map(data_map) / f"{item_id}.json"
    if not pad.exists():
        return None
    return json.loads(pad.read_text(encoding="utf-8"))


def verwijder_item(data_map: Path, item_id: str) -> None:
    pad = wachtrij_map(data_map) / f"{item_id}.json"
    if pad.exists():
        pad.unlink()


def verwerk_upload(bestand, data_map: Path, config, plant_naam: str | None, positie_handmatig: str | None) -> list[dict]:
    """Sla een geüpload bestand op en zet foto of videoframes in de wachtrij. Gooit InlaadFout bij problemen."""
    naam = secure_filename(bestand.filename or "") or "bestand"
    soort = bepaal_type(naam, config["FOTO_EXTENSIES"], config["VIDEO_EXTENSIES"])
    if soort is None:
        toegestaan = ", ".join(sorted(e.lstrip(".") for e in config["FOTO_EXTENSIES"] | config["VIDEO_EXTENSIES"]))
        raise InlaadFout(f"Het bestandstype van '{naam}' wordt niet ondersteund. Toegestaan: {toegestaan}.")
    batch = uuid.uuid4().hex[:8]
    doel = Path(data_map) / "origineel" / f"{batch}_{naam}"
    bestand.save(doel)
    if doel.stat().st_size == 0:
        doel.unlink(missing_ok=True)
        raise InlaadFout(f"Het bestand '{naam}' is leeg.")
    if soort == "foto":
        return [_verwerk_foto(doel, naam, data_map, plant_naam, positie_handmatig)]
    return _verwerk_video(doel, naam, data_map, config, plant_naam, positie_handmatig)


def _verwerk_foto(pad: Path, naam: str, data_map: Path, plant_naam, positie_handmatig) -> dict:
    try:
        laad_beeld(pad)  # valideert dat het bestand echt een afbeelding is
    except BeeldFout as fout:
        pad.unlink(missing_ok=True)
        raise InlaadFout(f"{fout} Controleer of het bestand niet beschadigd is.") from fout
    item = {
        "item_id": uuid.uuid4().hex[:12],
        "bestandsnaam": naam,
        "pad": str(pad),
        "origineel": str(pad),
        "bron": "foto",
        "video_tijd_s": None,
        "plant_naam": plant_naam or None,
        "positie_handmatig": positie_handmatig or None,
        "toegevoegd": _nu(),
    }
    log.info("Foto in wachtrij: %s", naam)
    return _bewaar_item(data_map, item)


def _verwerk_video(pad: Path, naam: str, data_map: Path, config, plant_naam, positie_handmatig) -> list[dict]:
    capture = cv2.VideoCapture(str(pad))
    if not capture.isOpened():
        capture.release()
        pad.unlink(missing_ok=True)
        raise InlaadFout(f"De video '{naam}' kon niet worden geopend. Controleer of het bestand niet beschadigd is.")
    fps = capture.get(cv2.CAP_PROP_FPS) or 0.0
    if fps <= 0:
        fps = 25.0
    stap = max(int(round(fps / float(config["VIDEO_FRAMES_PER_SECONDE"]))), 1)
    frames_map = wachtrij_map(data_map) / "frames"
    frames_map.mkdir(parents=True, exist_ok=True)
    items = []
    index = 0
    basis = datetime.now()  # elk frame krijgt het inlaadmoment plus zijn videotijd, zodat de tijdlijn klopt
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        if index % stap == 0:
            tijd_s = round(index / fps, 2)
            toegevoegd = (basis + timedelta(seconds=tijd_s)).isoformat(timespec="microseconds")
            frame_pad = frames_map / f"{pad.stem}_t{int(round(tijd_s)):04d}s.jpg"
            cv2.imwrite(str(frame_pad), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
            item = {
                "item_id": uuid.uuid4().hex[:12],
                "bestandsnaam": f"{naam} (frame op {tijd_s:.0f} s)",
                "pad": str(frame_pad),
                "origineel": str(pad),
                "bron": "videoframe",
                "video_tijd_s": tijd_s,
                "plant_naam": plant_naam or None,
                "positie_handmatig": positie_handmatig or None,
                "toegevoegd": toegevoegd,
            }
            items.append(_bewaar_item(data_map, item))
        index += 1
    capture.release()
    if not items:
        pad.unlink(missing_ok=True)
        raise InlaadFout(f"Uit de video '{naam}' konden geen frames worden gelezen. Controleer of het bestand niet beschadigd is.")
    log.info("Video %s: %d frames geëxtraheerd (%.1f fps, 1 frame per %.0f s)", naam, len(items), fps, 1 / float(config["VIDEO_FRAMES_PER_SECONDE"]))
    return items
