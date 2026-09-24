"""Configuratie van KasScan.

Alle instelbare waarden staan hier. Omgevingsvariabelen (uit .env) overschrijven de standaard.
De API-sleutel wordt NOOIT hier vastgelegd; die komt uitsluitend uit .env / de omgeving.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASIS_MAP = Path(__file__).resolve().parent.parent
load_dotenv(BASIS_MAP / ".env")

# --- Mappen (flat files) ----------------------------------------------------------------
DATA_MAP = Path(os.environ.get("KASSCAN_DATA_MAP", BASIS_MAP / "data"))

# --- Jev (TypeSafe AI) ------------------------------------------------------------------
# Model vastgepind op een vaste versie zodat gauntlet-resultaten reproduceerbaar zijn.
JEV_MODEL = os.environ.get("KASSCAN_JEV_MODEL", "jev-1.13.0")
JEV_TIMEOUT_S = float(os.environ.get("KASSCAN_JEV_TIMEOUT_S", "20"))
JEV_MAX_RETRIES = int(os.environ.get("KASSCAN_JEV_MAX_RETRIES", "1"))
JEV_RETRY_BUDGET_S = float(os.environ.get("KASSCAN_JEV_RETRY_BUDGET_S", "45"))
# Alleen voor tests: een httpx2-transport dat de echte verbinding vervangt (time-outsimulatie).
JEV_TRANSPORT = None

# --- Drempellogica voor betrouwbaarheid --------------------------------------------------
# >= DREMPEL_HOOG: direct gelogd; tussen LAAG en HOOG: menselijke controle nodig; < LAAG: onzeker.
DREMPEL_HOOG = float(os.environ.get("KASSCAN_DREMPEL_HOOG", "0.75"))
DREMPEL_LAAG = float(os.environ.get("KASSCAN_DREMPEL_LAAG", "0.45"))

# --- Configureerbare gewaslijst (naam -> beschrijving van kenmerken voor Jev) ------------
GEWASSEN = {
    "tomaat": (
        "Tomatenplant: samengestelde, gekartelde bladeren met matig groen, open groeiwijze; "
        "vaak ronde vruchten die rood, oranje of geel kleuren (rood/oranje aandeel met ronde blobs)."
    ),
    "komkommer": (
        "Komkommerplant: grote, brede, ruwe bladeren in fris tot donkergroen met hoge bladbedekking; "
        "langwerpige donkergroene vruchten; gele bloemen mogelijk."
    ),
    "paprika": (
        "Paprikaplant: gladde, glanzende, ovale bladeren in donkergroen; hoekige vruchten die "
        "groen, geel, oranje of rood zijn (grote, hoekige gekleurde blobs met lage rondheid)."
    ),
    "aubergine": (
        "Aubergineplant: grote, iets grijzig/donkergroene bladeren met licht paarse nerven; "
        "glanzende paarse tot zwart-paarse vruchten (paars aandeel)."
    ),
    "gerbera": (
        "Gerbera: lage rozet van gelobde bladeren met opvallende grote bloemen in roze, rood, "
        "oranje of geel (rond, hoog roze/oranje/geel aandeel met hoge rondheid)."
    ),
    "onbekend": "Geen van de andere gewassen of te weinig plantkenmerken om te bepalen.",
}

# --- Kasplattegrond (kap, rij, vak) ------------------------------------------------------
KAS = {
    "aantal_kappen": 3,
    "rijen_per_kap": 20,
    "vakken_per_rij": 5,
    "kap_breedte_m": 9.6,      # breedte van één kap in meters
    "rij_afstand_m": 0.48,     # afstand tussen rijen (kap_breedte / rijen_per_kap)
    "vak_lengte_m": 10.0,      # lengte van één vak langs de rij
    "oorsprong_lat": 52.0000,  # GPS van de hoek kap 1 / rij 1 / vak 1
    "oorsprong_lon": 4.5000,
    "richting_graden": 0.0,    # kompasrichting van de rijen (0 = noord)
}

# --- Bestandstypen en video --------------------------------------------------------------
FOTO_EXTENSIES = {".jpg", ".jpeg", ".png", ".heic", ".heif"}
VIDEO_EXTENSIES = {".mp4", ".mov"}
VIDEO_FRAMES_PER_SECONDE = 1.0
MAX_UPLOAD_MB = 300

# --- Flask ------------------------------------------------------------------------------
SECRET_KEY = os.environ.get("KASSCAN_SECRET_KEY", "kasscan-ontwikkel-sleutel")
