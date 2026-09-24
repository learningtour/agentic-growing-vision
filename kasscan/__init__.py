"""KasScan: beeldanalyse-app voor de glastuinbouw.

Flask-applicatie waarmee een teler foto's en video's uit de kas inlaadt, planten laat
herkennen en beoordelen op gezondheid (beslissingen via Jev / TypeSafe AI) en per plant
een dossier opbouwt inclusief positie in de kas.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask

from kasscan import config as standaardconfig


def create_app(overschrijvingen: dict | None = None) -> Flask:
    """Maak de Flask-app. `overschrijvingen` laat tests of scripts instellingen aanpassen."""
    app = Flask(__name__)
    app.config.from_object(standaardconfig)
    if overschrijvingen:
        app.config.update(overschrijvingen)

    # Mappen aanmaken (flat files: dossiers, media, wachtrij, logs)
    data_map = Path(app.config["DATA_MAP"])
    for sub in ("dossiers", "media", "wachtrij", "wachtrij/frames", "origineel", "logs", "markers"):
        (data_map / sub).mkdir(parents=True, exist_ok=True)
    app.config["DATA_MAP"] = data_map
    app.config["MAX_CONTENT_LENGTH"] = int(app.config["MAX_UPLOAD_MB"]) * 1024 * 1024

    _configureer_logging(app, data_map / "logs" / "kasscan.log")

    from kasscan.routes import bp

    app.register_blueprint(bp)
    _registreer_filters(app)
    app.logger.info("KasScan gestart (datamap: %s, Jev-model: %s)", data_map, app.config["JEV_MODEL"])
    return app


def _configureer_logging(app: Flask, logpad: Path) -> None:
    """Applicatielog naar bestand en console. Het bestand is de bron voor de 'schone logs'-controle."""
    formaat = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    bestand = RotatingFileHandler(logpad, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    bestand.setFormatter(formaat)
    bestand.setLevel(logging.INFO)
    wortel = logging.getLogger("kasscan")
    wortel.setLevel(logging.INFO)
    # Bij hergebruik in dezelfde proces (bijv. de gauntlet) oude bestandshandlers opruimen
    for h in list(wortel.handlers):
        if isinstance(h, RotatingFileHandler):
            wortel.removeHandler(h)
            h.close()
    wortel.addHandler(bestand)
    if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in wortel.handlers):
        console = logging.StreamHandler()
        console.setFormatter(formaat)
        wortel.addHandler(console)
    app.logger.handlers = []
    app.logger.propagate = False
    app.logger.addHandler(bestand)
    app.logger.setLevel(logging.INFO)
    # Ook de SDK-logger naar hetzelfde bestand, zodat Jev-aanroepen traceerbaar zijn
    sdk_log = logging.getLogger("typesafe_sdk")
    for h in list(sdk_log.handlers):
        if isinstance(h, RotatingFileHandler):
            sdk_log.removeHandler(h)
    sdk_log.addHandler(bestand)
    sdk_log.setLevel(logging.INFO)


def _registreer_filters(app: Flask) -> None:
    """Jinja-filters voor de Nederlandse weergave."""

    @app.template_filter("procent")
    def procent(waarde) -> str:
        try:
            return f"{float(waarde) * 100:.0f}%"
        except (TypeError, ValueError):
            return "–"

    @app.template_filter("datum_nl")
    def datum_nl(waarde) -> str:
        if not waarde:
            return "onbekend"
        try:
            from datetime import datetime

            d = datetime.fromisoformat(str(waarde))
            return d.strftime("%d-%m-%Y %H:%M")
        except ValueError:
            return str(waarde)

    @app.template_filter("json_mooi")
    def json_mooi(waarde) -> str:
        import json

        return json.dumps(waarde, ensure_ascii=False, indent=2)
