"""Flask-routes: de Nederlandstalige webinterface van KasScan."""

from __future__ import annotations

import io
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, send_from_directory, url_for

from kasscan import dossier as dossiers
from kasscan import inladen, markers
from kasscan.analyse import analyseer_wachtrij
from kasscan.inladen import InlaadFout

bp = Blueprint("kasscan", __name__)


def _cfg():
    return current_app.config


def _data_map() -> Path:
    return Path(_cfg()["DATA_MAP"])


@bp.route("/")
def index():
    alle = dossiers.alle(_data_map())
    wachtrij = inladen.lijst_wachtrij(_data_map())
    tellingen = {
        "dossiers": len(alle),
        "beelden": sum(len(d.get("tijdlijn", [])) for d in alle),
        "wachtrij": len(wachtrij),
        "controle": sum(1 for d in alle if d.get("status") == "menselijke controle nodig"),
    }
    return render_template("index.html", tellingen=tellingen, recent=alle[:6], jev_model=_cfg()["JEV_MODEL"])


@bp.route("/inladen", methods=["GET", "POST"])
def inladen_pagina():
    if request.method == "POST":
        bestanden = [b for b in request.files.getlist("bestanden") if b and b.filename]
        plant_naam = (request.form.get("plant_naam") or "").strip() or None
        positie_handmatig = (request.form.get("positie") or "").strip() or None
        if not bestanden:
            flash("Kies eerst één of meer bestanden.", "fout")
            return redirect(url_for("kasscan.inladen_pagina"))
        totaal = 0
        for b in bestanden:
            try:
                items = inladen.verwerk_upload(b, _data_map(), _cfg(), plant_naam, positie_handmatig)
            except InlaadFout as fout:
                flash(str(fout), "fout")
                continue
            totaal += len(items)
            if len(items) == 1 and items[0]["bron"] == "foto":
                flash(f"Foto '{b.filename}' toegevoegd aan de wachtrij.", "ok")
            else:
                flash(f"Video '{b.filename}': {len(items)} frames (1 per seconde) toegevoegd aan de wachtrij.", "ok")
        if totaal:
            return redirect(url_for("kasscan.wachtrij_pagina"))
        return redirect(url_for("kasscan.inladen_pagina"))
    return render_template("inladen.html", foto_ext=sorted(_cfg()["FOTO_EXTENSIES"]), video_ext=sorted(_cfg()["VIDEO_EXTENSIES"]))


@bp.route("/wachtrij")
def wachtrij_pagina():
    items = inladen.lijst_wachtrij(_data_map())
    return render_template("wachtrij.html", items=items)


@bp.route("/wachtrij/beeld/<item_id>")
def wachtrij_beeld(item_id: str):
    item = inladen.laad_item(_data_map(), item_id)
    if not item:
        abort(404)
    pad = Path(item["pad"])
    if pad.suffix.lower() in (".jpg", ".jpeg", ".png"):
        return send_file(pad)
    # HEIC e.d. omzetten naar JPEG voor de browser
    from kasscan.features import BeeldFout, laad_beeld
    import cv2

    try:
        bgr = laad_beeld(pad)
    except BeeldFout:
        abort(404)
    ok, buf = cv2.imencode(".jpg", bgr)
    return send_file(io.BytesIO(buf.tobytes()), mimetype="image/jpeg")


@bp.route("/wachtrij/verwijder/<item_id>", methods=["POST"])
def wachtrij_verwijder(item_id: str):
    inladen.verwijder_item(_data_map(), item_id)
    flash("Item uit de wachtrij verwijderd.", "ok")
    return redirect(url_for("kasscan.wachtrij_pagina"))


@bp.route("/analyseer", methods=["POST"])
def analyseer():
    item_ids = request.form.getlist("item_id") or None
    records = analyseer_wachtrij(_data_map(), _cfg(), item_ids)
    if not records:
        flash("De wachtrij is leeg; er is niets geanalyseerd.", "fout")
        return redirect(url_for("kasscan.wachtrij_pagina"))
    geslaagd = [r for r in records if r.get("jev") and "antwoorden" in r["jev"]]
    mislukt = [r for r in records if r not in geslaagd]
    flash(f"{len(geslaagd)} beeld(en) beoordeeld door Jev.", "ok")
    for r in mislukt:
        flash(f"{r['bestandsnaam']}: {' '.join(r['meldingen']) or r['status']}", "fout")
    laatste = next((r for r in records if r.get("plant_id")), None)
    if laatste and len({r.get("plant_id") for r in records if r.get("plant_id")}) == 1:
        return redirect(url_for("kasscan.dossier_pagina", plant_id=laatste["plant_id"]))
    return redirect(url_for("kasscan.dossiers_pagina"))


@bp.route("/dossiers")
def dossiers_pagina():
    soort = request.args.get("soort") or None
    status = request.args.get("status") or None
    locatie = request.args.get("locatie") or None
    alle = dossiers.alle(_data_map())
    gefilterd = dossiers.filter_dossiers(alle, soort, status, locatie)
    return render_template(
        "dossiers.html",
        dossiers=gefilterd,
        filters=dossiers.beschikbare_filters(alle),
        gekozen={"soort": soort or "", "status": status or "", "locatie": locatie or ""},
        totaal=len(alle),
    )


@bp.route("/dossier/<plant_id>")
def dossier_pagina(plant_id: str):
    d = dossiers.laad(_data_map(), plant_id)
    if not d:
        abort(404)
    return render_template("dossier.html", dossier=d, kas=_cfg()["KAS"], alle_posities=_posities_overzicht())


@bp.route("/media/<plant_id>/<bestand>")
def media(plant_id: str, bestand: str):
    return send_from_directory(_data_map() / "media" / plant_id, bestand)


def _posities_overzicht() -> list[dict]:
    uit = []
    for d in dossiers.alle(_data_map()):
        p = d.get("positie") or {}
        if p.get("code"):
            uit.append({"plant_id": d["plant_id"], "naam": d["naam"], "code": p["code"], "kap": p["kap"], "rij": p["rij"], "vak": p["vak"], "status": d.get("status"), "gezondheid": d.get("gezondheid")})
    return uit


@bp.route("/plattegrond")
def plattegrond():
    return render_template("plattegrond.html", kas=_cfg()["KAS"], posities=_posities_overzicht(), gekozen=request.args.get("plant") or "")


@bp.route("/markers", methods=["GET"])
def markers_pagina():
    return render_template("markers.html", kas=_cfg()["KAS"])


@bp.route("/markers/pdf", methods=["GET", "POST"])
def markers_pdf():
    bron = request.form if request.method == "POST" else request.args
    kas = _cfg()["KAS"]
    try:
        kap = int(bron.get("kap", 1))
        rij_van = int(bron.get("rij_van", 1))
        rij_tot = int(bron.get("rij_tot", rij_van))
        vakken = [int(v) for v in bron.getlist("vak")] or None
        if rij_tot < rij_van:
            raise ValueError("De laatste rij moet groter of gelijk zijn aan de eerste rij.")
        pad = _data_map() / "markers" / f"markers_kap{kap}_rij{rij_van}-{rij_tot}.pdf"
        posities = markers.genereer_markers_pdf(kas, kap, rij_van, rij_tot, vakken, pad)
        markers.schrijf_koppeling(kas, posities, _data_map())
    except ValueError as fout:
        flash(f"De markers konden niet worden gemaakt: {fout}", "fout")
        return redirect(url_for("kasscan.markers_pagina"))
    current_app.logger.info("Marker-PDF gegenereerd: %s (%d markers)", pad.name, len(posities))
    return send_file(pad, as_attachment=True, download_name=pad.name, mimetype="application/pdf")


@bp.route("/api/dossier/<plant_id>")
def api_dossier(plant_id: str):
    d = dossiers.laad(_data_map(), plant_id)
    if not d:
        return {"fout": "Dossier niet gevonden."}, 404
    return d


@bp.route("/api/dossiers")
def api_dossiers():
    alle = dossiers.alle(_data_map())
    gefilterd = dossiers.filter_dossiers(alle, request.args.get("soort") or None, request.args.get("status") or None, request.args.get("locatie") or None)
    return {"aantal": len(gefilterd), "dossiers": [{k: v for k, v in d.items() if k != "tijdlijn"} for d in gefilterd]}


@bp.route("/api/wachtrij")
def api_wachtrij():
    return {"items": inladen.lijst_wachtrij(_data_map())}


@bp.app_errorhandler(404)
def niet_gevonden(_):
    return render_template("fout.html", titel="Pagina niet gevonden", melding="De opgevraagde pagina of het dossier bestaat niet."), 404


@bp.app_errorhandler(413)
def te_groot(_):
    return render_template("fout.html", titel="Bestand te groot", melding=f"Het bestand is groter dan {_cfg()['MAX_UPLOAD_MB']} MB."), 413
