"""De KasScan-gauntlet: negen poorten, altijd allemaal, echt uitgevoerd tegen de app met de testset.

Gebruik: python gauntlet/run_gauntlet.py [--ronde N] [--geen-screenshots]

Per ronde ontstaat gauntlet/resultaten/ronde_N/ met bewijs (JSON, HTML-snapshots, screenshots,
frames, PDF, gerasterde markerpagina's) en een regel per poort in GAUNTLET_LOG.md.
Poort 3 en 4 draaien ALTIJD met echte Jev-aanroepen; alleen poort 8 simuleert een time-out.
"""

from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import re
import shutil
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

BASIS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASIS))

import httpx2  # noqa: E402
import numpy as np  # noqa: E402

from kasscan import create_app  # noqa: E402
from kasscan import dossier as dossiers  # noqa: E402
from kasscan.advies import stel_advies_samen  # noqa: E402
from kasscan.features import extraheer_features, laad_beeld  # noqa: E402
from kasscan.jev_client import LABELS_OP_VOLGORDE, bepaal_label  # noqa: E402
from kasscan.positie import herken_markers  # noqa: E402

TESTDATA = BASIS / "testdata"
LOGBESTAND = BASIS / "GAUNTLET_LOG.md"
VERPLICHTE_VRAGEN = ["soort", "ziekte_aanwezig", "ziektecategorie", "ernst", "groeiachterstand", "gezondheid"]
FOTO_PLANTEN = {
    "tomaat_gezond_dag1.jpg": "Tomaat A",
    "tomaat_gezond_dag2.jpg": "Tomaat A",
    "tomaat_gezond_dag3.jpg": "Tomaat A",
    "tomaat_gele_vlekken.jpg": "Tomaat B",
    "komkommer_meeldauw.png": "Komkommer 1",
    "paprika_bruine_necrose.jpg": "Paprika 1",
    "aubergine_klein.heic": "Aubergine 1",
    "gerbera_bloem.jpg": "Gerbera 1",
    "plant_met_marker.jpg": "Plant met marker",
}
VIDEOS = {"kasrondgang.mp4": "Kasrondgang", "kasrondgang_kort.mov": "Kasrondgang kort"}
ENGELSE_WOORDEN = ["Upload", "Submit", "Delete", "Error", "Search", "Home", "Not Found", "Queue", "Dashboard", "Settings", "Loading", "Warning", "Success", "Cancel", "Download", "Browse", "Choose file", "Page not found"]


class Poort:
    """Resultaat van één poort met bewijsregels."""

    def __init__(self, nummer: int, naam: str):
        self.nummer, self.naam = nummer, naam
        self.geslaagd = True
        self.bewijs: list[str] = []
        self.fouten: list[str] = []

    def controleer(self, conditie: bool, tekst: str) -> bool:
        (self.bewijs if conditie else self.fouten).append(("OK: " if conditie else "FOUT: ") + tekst)
        if not conditie:
            self.geslaagd = False
        return conditie

    def noteer(self, tekst: str) -> None:
        self.bewijs.append(tekst)


class Gauntlet:
    def __init__(self, ronde: int, screenshots: bool):
        self.ronde = ronde
        self.map = BASIS / "gauntlet" / "resultaten" / f"ronde_{ronde}"
        if self.map.exists():
            shutil.rmtree(self.map)
        self.map.mkdir(parents=True)
        self.data_map = self.map / "data"
        self.screenshots = screenshots
        self.app = create_app({"DATA_MAP": self.data_map, "TESTING": True, "SECRET_KEY": "gauntlet", "JEV_TRANSPORT": None})
        self.client = self.app.test_client()
        self.poorten: list[Poort] = []
        self.verwacht = json.loads((TESTDATA / "verwacht.json").read_text(encoding="utf-8"))
        self._server = None
        self._poort_nr = None

    # ---------------------------------------------------------------- hulpfuncties
    def bewijsmap(self, nummer: int) -> Path:
        m = self.map / f"poort_{nummer}"
        m.mkdir(exist_ok=True)
        return m

    def rel(self, pad: Path) -> str:
        return str(Path(pad).relative_to(BASIS))

    def schrijf(self, nummer: int, naam: str, inhoud) -> str:
        pad = self.bewijsmap(nummer) / naam
        if isinstance(inhoud, (dict, list)):
            pad.write_text(json.dumps(inhoud, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        elif isinstance(inhoud, bytes):
            pad.write_bytes(inhoud)
        else:
            pad.write_text(str(inhoud), encoding="utf-8")
        return self.rel(pad)

    def upload(self, bestandsnaam: str, plant_naam: str = "", positie: str = "", client=None):
        client = client or self.client
        with open(TESTDATA / bestandsnaam, "rb") as f:
            data = {"bestanden": (f, bestandsnaam), "plant_naam": plant_naam, "positie": positie}
            return client.post("/inladen", data=data, content_type="multipart/form-data", follow_redirects=True)

    def wachtrij(self, client=None) -> list[dict]:
        return (client or self.client).get("/api/wachtrij").get_json()["items"]

    def alle_records(self, data_map: Path | None = None) -> list[dict]:
        uit = []
        for d in dossiers.alle(data_map or self.data_map):
            for r in d["tijdlijn"]:
                r = dict(r)
                r["plant_id"], r["plant_naam"] = d["plant_id"], d["naam"]
                uit.append(r)
        return uit

    def record_voor(self, bestandsnaam: str, data_map: Path | None = None) -> dict | None:
        kandidaten = [r for r in self.alle_records(data_map) if r["bestandsnaam"] == bestandsnaam]
        return kandidaten[-1] if kandidaten else None

    def screenshot(self, nummer: int, pad_url: str, naam: str) -> str | None:
        """Screenshot van een pagina via een live server en Chromium; valt terug op een HTML-snapshot."""
        html = self.client.get(pad_url).get_data(as_text=True)
        snapshot = self.schrijf(nummer, naam + ".html", html)
        if not self.screenshots:
            return snapshot
        try:
            if self._server is None:
                import logging

                from werkzeug.serving import make_server

                logging.getLogger("werkzeug").setLevel(logging.ERROR)
                self._server = make_server("127.0.0.1", 0, self.app)
                self._poort_nr = self._server.server_port
                threading.Thread(target=self._server.serve_forever, daemon=True).start()
            from playwright.sync_api import sync_playwright

            binaire = _chromium_binaire()
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=binaire) if binaire else p.chromium.launch()
                pagina = browser.new_page(viewport={"width": 1280, "height": 900})
                pagina.goto(f"http://127.0.0.1:{self._poort_nr}{pad_url}", wait_until="networkidle")
                png = self.bewijsmap(nummer) / (naam + ".png")
                pagina.screenshot(path=str(png), full_page=True)
                browser.close()
            return self.rel(png)
        except Exception as fout:  # noqa: BLE001 - screenshots zijn bewijs, geen slagingscriterium
            self.schrijf(nummer, naam + ".screenshot_fout.txt", f"{type(fout).__name__}: {fout}")
            return snapshot

    def sluit(self):
        if self._server is not None:
            self._server.shutdown()

    # ---------------------------------------------------------------- poorten
    def poort_1_inladen(self) -> Poort:
        p = Poort(1, "Inladen")
        resultaten = {}
        for naam, plant in FOTO_PLANTEN.items():
            voor = len(self.wachtrij())
            r = self.upload(naam, plant)
            na = self.wachtrij()
            resultaten[naam] = {"status": r.status_code, "items_toegevoegd": len(na) - voor}
            p.controleer(r.status_code == 200 and len(na) - voor == 1, f"{naam} ({Path(naam).suffix}) geaccepteerd als foto: 1 wachtrij-item")
        for naam, plant in VIDEOS.items():
            voor = {i["item_id"] for i in self.wachtrij()}
            r = self.upload(naam, plant)
            nieuw = [i for i in self.wachtrij() if i["item_id"] not in voor]
            verwacht_frames = self.verwacht["bestanden"][naam]["verwachte_frames"]
            frames_ok = all(i["bron"] == "videoframe" and Path(i["pad"]).exists() and Path(i["pad"]).stat().st_size > 0 for i in nieuw)
            resultaten[naam] = {"status": r.status_code, "frames": [(i["bestandsnaam"], i["video_tijd_s"], i["pad"]) for i in nieuw]}
            p.controleer(r.status_code == 200 and len(nieuw) == verwacht_frames and frames_ok, f"{naam}: {len(nieuw)} frames geëxtraheerd (verwacht {verwacht_frames}, 1 per seconde), alle framebestanden bestaan")
            for i in nieuw:
                shutil.copy(i["pad"], self.bewijsmap(1) / Path(i["pad"]).name)
        html = self.client.get("/wachtrij").get_data(as_text=True)
        p.controleer(html.count("data-item-id=") == len(self.wachtrij()), f"wachtrijpagina toont alle {len(self.wachtrij())} items")
        p.controleer("videoframe" in html, "videoframes verschijnen als zodanig in de wachtrij-UI")
        p.noteer("bewijs: " + self.schrijf(1, "upload_resultaten.json", resultaten))
        p.noteer("bewijs: " + self.schrijf(1, "wachtrij.json", self.wachtrij()))
        p.noteer("bewijs: " + (self.screenshot(1, "/wachtrij", "wachtrij") or ""))
        return p

    def poort_2_features(self) -> Poort:
        p = Poort(2, "Feature-extractie")
        states = {}
        verplicht = ["beeld", "plant", "kleuren_totaal", "kleuren_in_plant", "zones", "vlekken", "vruchten_bloemen", "bladvorm", "textuur", "samenvatting"]

        def geldig(obj) -> bool:
            if isinstance(obj, dict):
                return all(geldig(v) for v in obj.values())
            if isinstance(obj, list):
                return all(geldig(v) for v in obj)
            if isinstance(obj, float):
                return math.isfinite(obj)
            return isinstance(obj, (int, str, bool)) or obj is None

        for item in self.wachtrij():
            try:
                state = extraheer_features(laad_beeld(item["pad"]))
                json.dumps(state)
            except Exception as fout:  # noqa: BLE001
                p.controleer(False, f"{item['bestandsnaam']}: feature-extractie faalde: {fout}")
                continue
            ok = all(k in state for k in verplicht) and geldig(state) and len(state["zones"]) == 9 and state["samenvatting"]
            p.controleer(ok, f"{item['bestandsnaam']}: valide, gevulde JSON-state ({len(json.dumps(state))} tekens, 9 zones)")
            states[item["bestandsnaam"]] = state
        a, b = states.get("tomaat_gezond_dag1.jpg"), states.get("komkommer_meeldauw.png")
        if a and b:
            verschil = [k for k in ("plant", "kleuren_totaal", "vlekken", "bladvorm", "textuur") if a[k] != b[k]]
            p.controleer(a != b and len(verschil) >= 3, f"tomaat_gezond_dag1.jpg en komkommer_meeldauw.png geven verschillende states (verschillend in: {', '.join(verschil)})")
            p.noteer(f"voorbeeld: bedekking {a['plant']['bedekking']} vs {b['plant']['bedekking']}; witte vlekken {a['vlekken']['wit_grijs']['aantal']} vs {b['vlekken']['wit_grijs']['aantal']}")
        else:
            p.controleer(False, "vergelijkingsbeelden ontbreken in de wachtrij")
        p.noteer("bewijs: " + self.schrijf(2, "states.json", states))
        return p

    def poort_3_soort(self) -> Poort:
        p = Poort(3, "Soortherkenning (echte Jev-call)")
        p.noteer(f"Jev-model: {self.app.config['JEV_MODEL']} via {os.environ.get('TYPESAFE_BASE_URL', 'https://api.typesafe.ai')}/v1/systemone; JEV_TRANSPORT={self.app.config.get('JEV_TRANSPORT')}")
        r = self.client.post("/analyseer", follow_redirects=True)
        p.controleer(r.status_code == 200, f"POST /analyseer -> {r.status_code}")
        gewassen = set(self.app.config["GEWASSEN"])
        overzicht = {}
        for naam in FOTO_PLANTEN:
            rec = self.record_voor(naam)
            if not rec:
                p.controleer(False, f"{naam}: geen record in een dossier")
                continue
            jev = rec.get("jev") or {}
            if "antwoorden" not in jev:
                p.controleer(False, f"{naam}: geen Jev-antwoord ({jev.get('fout') or rec.get('status')})")
                overzicht[naam] = {"fout": jev.get("fout"), "oorzaak": jev.get("oorzaak")}
                continue
            s = jev["antwoorden"]["soort"]
            overzicht[naam] = {"soort": s["waarde"], "betrouwbaarheid": s["betrouwbaarheid"], "label": s["label"], "request_id": jev.get("request_id"), "model": jev.get("model")}
            ok = s["waarde"] in gewassen and isinstance(s["betrouwbaarheid"], float) and 0 <= s["betrouwbaarheid"] <= 1 and bool(jev.get("request_id"))
            p.controleer(ok, f"{naam}: soort '{s['waarde']}' met betrouwbaarheid {s['betrouwbaarheid']:.0%} (Jev request {jev.get('request_id')}, model {jev.get('model')})")
            html = self.client.get(f"/dossier/{rec['plant_id']}").get_data(as_text=True)
            zichtbaar = f'data-vraag="soort"' in html and s["waarde"] in html and f"{s['betrouwbaarheid'] * 100:.0f}%" in html
            p.controleer(zichtbaar, f"{naam}: soort en betrouwbaarheid zichtbaar in de dossier-UI")
        p.noteer("bewijs: " + self.schrijf(3, "soortherkenning.json", overzicht))
        rec = self.record_voor("tomaat_gele_vlekken.jpg")
        if rec:
            p.noteer("bewijs: " + (self.screenshot(3, f"/dossier/{rec['plant_id']}", "dossier_tomaat_b") or ""))
        return p

    def poort_4_gezondheid(self) -> Poort:
        p = Poort(4, "Gezondheidsbeoordeling (echte Jev-call)")
        hoog, laag = float(self.app.config["DREMPEL_HOOG"]), float(self.app.config["DREMPEL_LAAG"])
        overzicht = {}
        for naam in FOTO_PLANTEN:
            rec = self.record_voor(naam)
            jev = (rec or {}).get("jev") or {}
            if "antwoorden" not in jev:
                p.controleer(False, f"{naam}: geen Jev-uitkomsten ({jev.get('fout') or (rec or {}).get('status')})")
                continue
            a = jev["antwoorden"]
            ontbrekend = [v for v in VERPLICHTE_VRAGEN if v not in a]
            p.controleer(not ontbrekend, f"{naam}: volledige set uitkomsten (ziekte {a.get('ziekte_aanwezig', {}).get('waarde')}, categorie {a.get('ziektecategorie', {}).get('waarde')}, ernst {a.get('ernst', {}).get('waarde')}, groeiachterstand {a.get('groeiachterstand', {}).get('waarde')}, gezondheid {a.get('gezondheid', {}).get('waarde')})")
            labels_ok = all(a[v]["label"] == bepaal_label(a[v]["betrouwbaarheid"], hoog, laag) for v in VERPLICHTE_VRAGEN if v in a)
            status_verwacht = max((a[v]["label"] for v in VERPLICHTE_VRAGEN if v in a), key=LABELS_OP_VOLGORDE.index)
            p.controleer(labels_ok and jev["status"] == status_verwacht == rec["status"], f"{naam}: drempellogica correct (labels per vraag, status '{rec['status']}')")
            advies = rec.get("advies") or {}
            verwacht_advies = stel_advies_samen(jev)
            p.controleer(advies == verwacht_advies and advies.get("acties"), f"{naam}: advies '{advies.get('kop')}' komt uit de bibliotheek (sleutel {advies.get('sleutel')})")
            html = self.client.get(f"/dossier/{rec['plant_id']}").get_data(as_text=True)
            p.controleer(advies.get("kop", "@@") in html and all(a[v]["label"] in html for v in VERPLICHTE_VRAGEN if v in a), f"{naam}: advies en labels zichtbaar in de UI")
            overzicht[naam] = {v: {"waarde": a[v]["waarde"], "betrouwbaarheid": a[v]["betrouwbaarheid"], "label": a[v]["label"]} for v in VERPLICHTE_VRAGEN if v in a}
            overzicht[naam]["status"] = jev["status"]
            overzicht[naam]["advies"] = advies.get("kop")
        p.noteer("bewijs: " + self.schrijf(4, "gezondheid.json", overzicht))
        rec = self.record_voor("komkommer_meeldauw.png")
        if rec:
            p.noteer("bewijs: " + (self.screenshot(4, f"/dossier/{rec['plant_id']}", "dossier_komkommer") or ""))
        return p

    def poort_5_logging(self) -> Poort:
        p = Poort(5, "Logging en filters")
        d = dossiers.zoek_op_naam(self.data_map, "Tomaat A")
        if not d:
            p.controleer(False, "dossier 'Tomaat A' ontbreekt")
            return p
        tl = d["tijdlijn"]
        datums = [r["datum_opname"] for r in tl]
        p.controleer(len(tl) == 3, f"Tomaat A heeft {len(tl)} beelden in de tijdlijn")
        p.controleer(datums == sorted(datums) and datums == ["2026-09-01T09:30:00", "2026-09-08T09:30:00", "2026-09-15T09:30:00"], f"tijdlijn chronologisch op EXIF-datum: {datums}")
        volledig = all(r.get("state") and r.get("positie") and r.get("datum_opname") and r.get("mediapad") and (self.data_map / "media" / r["mediapad"]).exists() for r in tl)
        p.controleer(volledig, "elk beeld heeft state, positie, datum en mediabestand")
        groei = [r["state"].get("groei_tov_eerder", {}).get("eerder_beeld_beschikbaar") for r in tl]
        p.controleer(groei == [False, True, True], f"groeimaat t.o.v. eerdere beelden aanwezig vanaf het tweede beeld: {groei}")
        p.controleer(all("antwoorden" in (r.get("jev") or {}) for r in tl), "elk beeld heeft Jev-uitkomsten met betrouwbaarheden")
        html = self.client.get(f"/dossier/{d['plant_id']}").get_data(as_text=True)
        p.controleer(html.count('class="kaart beeld"') == 3, "dossierpagina toont drie beeldkaarten")

        alle = dossiers.alle(self.data_map)
        filters = {}

        def test_filter(param: str, waarde: str, verwacht_ids: set[str], omschrijving: str):
            api = self.client.get(f"/api/dossiers?{param}={waarde}").get_json()
            gekregen = {x["plant_id"] for x in api["dossiers"]}
            html = self.client.get(f"/dossiers?{param}={waarde}").get_data(as_text=True)
            in_html = set(re.findall(r'data-plant-id="([^"]+)"', html))
            filters[f"{param}={waarde}"] = {"verwacht": sorted(verwacht_ids), "api": sorted(gekregen), "html": sorted(in_html)}
            p.controleer(gekregen == verwacht_ids == in_html and verwacht_ids, f"filter {omschrijving}: {len(verwacht_ids)} dossier(s), API en UI kloppen met de dossierbestanden")

        soort = d.get("soort")
        if soort:
            test_filter("soort", soort, {x["plant_id"] for x in alle if x.get("soort") == soort}, f"soort={soort}")
        andere_soorten = {x["soort"] for x in alle if x.get("soort") and x["soort"] != soort}
        if andere_soorten:
            s2 = sorted(andere_soorten)[0]
            test_filter("soort", s2, {x["plant_id"] for x in alle if x.get("soort") == s2}, f"soort={s2} (sluit Tomaat A uit: {d['plant_id'] not in {x['plant_id'] for x in alle if x.get('soort') == s2}})")
        else:
            p.noteer("alle dossiers hebben dezelfde soort; uitsluiting via soort niet apart testbaar in deze ronde")
        for st in sorted({x["status"] for x in alle if x.get("status")}):
            test_filter("status", st.replace(" ", "+"), {x["plant_id"] for x in alle if x.get("status") == st}, f"status={st}")
        test_filter("locatie", "KAP2", {x["plant_id"] for x in alle if ((x.get("positie") or {}).get("code") or "").startswith("KAP2")}, "locatie=KAP2")
        test_filter("locatie", "KAP1-RIJ3-VAK2", {x["plant_id"] for x in alle if (x.get("positie") or {}).get("code") == "KAP1-RIJ3-VAK2"}, "locatie=KAP1-RIJ3-VAK2")
        p.noteer("bewijs: " + self.schrijf(5, "filters.json", filters))
        p.noteer("bewijs: " + self.schrijf(5, "dossier_tomaat_a.json", d))
        p.noteer("bewijs: " + (self.screenshot(5, f"/dossier/{d['plant_id']}", "tijdlijn_tomaat_a") or ""))
        p.noteer("bewijs: " + (self.screenshot(5, "/dossiers?locatie=KAP2", "dossiers_filter_kap2") or ""))
        return p

    def poort_6_positie(self) -> Poort:
        p = Poort(6, "Positie")
        verwacht_gps = self.verwacht["gps"]["tomaat_gezond_dag1.jpg"]
        rec = self.record_voor("tomaat_gezond_dag1.jpg")
        pos = (rec or {}).get("positie") or {}
        gps = pos.get("gps") or {}
        gps_ok = bool(gps) and abs(gps.get("lat", 0) - verwacht_gps["lat"]) < 1e-4 and abs(gps.get("lon", 0) - verwacht_gps["lon"]) < 1e-4
        p.controleer(gps_ok, f"EXIF-GPS uitgelezen uit tomaat_gezond_dag1.jpg: {gps} (verwacht {verwacht_gps['lat']}, {verwacht_gps['lon']})")
        p.controleer(pos.get("bron") == "gps" and pos.get("code") == verwacht_gps["code"], f"GPS naar plattegrond: {pos.get('code')} via bron '{pos.get('bron')}' (verwacht {verwacht_gps['code']})")
        rec_h = self.record_voor("aubergine_klein.heic")
        pos_h = (rec_h or {}).get("positie") or {}
        p.controleer(pos_h.get("code") == self.verwacht["gps"]["aubergine_klein.heic"]["code"], f"EXIF-GPS uit HEIC: {pos_h.get('code')}")
        rec_z = self.record_voor("paprika_bruine_necrose.jpg")
        pos_z = (rec_z or {}).get("positie") or {}
        p.controleer(pos_z.get("gps") is None and "Geen GPS-gegevens" in (pos_z.get("melding") or ""), "foto zonder GPS krijgt melding 'Geen GPS-gegevens'")
        m = self.verwacht["marker"]
        rec_m = self.record_voor(m["bestand"])
        pos_m = (rec_m or {}).get("positie") or {}
        p.controleer(pos_m.get("code") == m["code"] and pos_m.get("bron") == "marker", f"markerfoto levert {pos_m.get('code')} via bron '{pos_m.get('bron')}' (verwacht {m['code']}, marker-id {m['marker_id']})")
        html = self.client.get("/plattegrond").get_data(as_text=True)
        p.controleer(f'data-positie="{m["code"]}"' in html and f'data-positie="{verwacht_gps["code"]}"' in html, "beide posities verschijnen als stip op de kasplattegrond")
        if rec_m:
            dh = self.client.get(f"/dossier/{rec_m['plant_id']}").get_data(as_text=True)
            p.controleer(m["code"] in dh and 'class="plattegrond"' in dh and "gekozen" in dh, "dossierpagina toont de positie en de plattegrond met de plant gemarkeerd")
        p.noteer("bewijs: " + self.schrijf(6, "posities.json", {"gps_foto": pos, "heic": pos_h, "zonder_gps": pos_z, "marker": pos_m}))
        p.noteer("bewijs: " + (self.screenshot(6, "/plattegrond", "plattegrond") or ""))
        return p

    def poort_7_markers(self) -> Poort:
        p = Poort(7, "Markergenerator (rondgangtest)")
        kas = self.app.config["KAS"]
        r = self.client.post("/markers/pdf", data={"kap": "2", "rij_van": "13", "rij_tot": "15", "vak": ["1", "2", "3", "4", "5"]})
        p.controleer(r.status_code == 200 and r.mimetype == "application/pdf" and r.data.startswith(b"%PDF"), f"POST /markers/pdf -> {r.status_code} {r.mimetype}, {len(r.data)} bytes")
        pdf_pad = self.bewijsmap(7) / "markers_kap2_rij13-15.pdf"
        pdf_pad.write_bytes(r.data)
        verwachte_codes = {f"KAP2-RIJ{rij}-VAK{vak}" for rij in (13, 14, 15) for vak in range(1, 6)}
        gevonden: dict[str, dict] = {}
        pdf_tekst = ""
        try:
            import pymupdf

            doc = pymupdf.open(str(pdf_pad))
            for i, pagina in enumerate(doc):
                pix = pagina.get_pixmap(dpi=200)
                png = self.bewijsmap(7) / f"pagina_{i + 1}.png"
                pix.save(str(png))
                # De pagina 'fotograferen' zoals poort 6 dat doet: bestand laden en markers herkennen
                for mk in herken_markers(laad_beeld(png), kas):
                    gevonden[mk["code"]] = {"marker_id": mk["marker_id"], "pagina": i + 1, "type": mk["type"]}
                pdf_tekst += pagina.get_text()
            doc.close()
        except Exception as fout:  # noqa: BLE001
            p.controleer(False, f"PDF rasteriseren/herkennen mislukt: {type(fout).__name__}: {fout}")
        p.controleer(len(verwachte_codes) >= 10, f"PDF bevat {len(verwachte_codes)} unieke markers (minimaal 10)")
        p.controleer(set(gevonden) == verwachte_codes, f"rondgang: {len(gevonden)} van {len(verwachte_codes)} markers correct teruggelezen uit de gerasterde PDF via poort-6-herkenning")
        ontbrekende_tekst = sorted(c for c in verwachte_codes if c not in pdf_tekst)
        p.controleer(not ontbrekende_tekst, f"leesbare codering staat als tekst onder elke marker in de PDF (ontbrekend: {ontbrekende_tekst or 'geen'})")
        p.controleer(len({g["marker_id"] for g in gevonden.values()}) == len(gevonden), "alle teruggelezen marker-id's zijn uniek")
        p.noteer("bewijs: " + self.rel(pdf_pad))
        p.noteer("bewijs: " + self.schrijf(7, "rondgang.json", {"verwacht": sorted(verwachte_codes), "gevonden": gevonden}))
        return p

    def poort_8_robuustheid(self) -> Poort:
        p = Poort(8, "Robuustheid")
        # a. corrupt bestand
        voor = len(self.wachtrij())
        r = self.upload("corrupt.jpg", "Corrupt")
        html = r.get_data(as_text=True)
        p.controleer(r.status_code == 200 and "kon niet als afbeelding worden gelezen" in html and len(self.wachtrij()) == voor, "corrupt.jpg: nette Nederlandse melding, niets in de wachtrij, geen crash")
        self.schrijf(8, "corrupt_melding.html", html)
        # b. foto zonder EXIF (en zonder marker)
        self.upload("zonder_exif.jpg", "Zonder EXIF")
        r = self.client.post("/analyseer", follow_redirects=True)
        rec = self.record_voor("zonder_exif.jpg")
        meld = " ".join((rec or {}).get("meldingen", []))
        p.controleer(r.status_code == 200 and rec is not None and "Geen EXIF-gegevens" in meld and "Geen GPS-gegevens" in meld, f"zonder_exif.jpg: verwerkt met melding '{meld[:120]}…'")
        p.controleer("Geen positiemarker herkend" in meld and (rec or {}).get("positie", {}).get("bron") == "onbekend", "foto zonder marker: melding 'Geen positiemarker herkend', positie onbekend zonder crash")
        # c. onbekend bestandstype
        with open(TESTDATA / "verwacht.json", "rb") as f:
            r = self.client.post("/inladen", data={"bestanden": (f, "notities.txt")}, content_type="multipart/form-data", follow_redirects=True)
        p.controleer(r.status_code == 200 and "wordt niet ondersteund" in r.get_data(as_text=True), "onbekend bestandstype (.txt): nette melding")
        # d. Jev time-out (gesimuleerd via een transport dat een ReadTimeout gooit)
        pogingen = {"n": 0}

        def timeout_handler(request):
            pogingen["n"] += 1
            raise httpx2.ReadTimeout("gesimuleerde time-out", request=request)

        self.app.config["JEV_TRANSPORT"] = httpx2.MockTransport(timeout_handler)
        try:
            self.upload("gerbera_bloem.jpg", "Gerbera time-out")
            r = self.client.post("/analyseer", follow_redirects=True)
            html = r.get_data(as_text=True)
        finally:
            self.app.config["JEV_TRANSPORT"] = None
        recs = [x for x in self.alle_records() if x["plant_naam"] == "Gerbera time-out"]
        rec = recs[-1] if recs else None
        fout = ((rec or {}).get("jev") or {}).get("fout") or ""
        p.controleer(r.status_code == 200 and rec is not None and rec["status"] == "AI-beoordeling mislukt" and "time-out" in fout, f"Jev time-out ({pogingen['n']} pogingen): status '{(rec or {}).get('status')}', melding '{fout[:90]}'")
        p.controleer("time-out" in html and rec is not None and rec.get("state") is not None, "time-outmelding zichtbaar in de UI en state bewaard in het dossier")
        self.schrijf(8, "timeout_record.json", rec or {})
        if rec:
            p.noteer("bewijs: " + (self.screenshot(8, f"/dossier/{rec['plant_id']}", "dossier_timeout") or ""))
        # e. het log bevat geen tracebacks of ERROR-regels na al deze fouten
        log = (self.data_map / "logs" / "kasscan.log").read_text(encoding="utf-8")
        p.controleer("Traceback" not in log and " ERROR " not in log and " CRITICAL " not in log, "applicatielog zonder tracebacks of ERROR-regels na alle foutscenario's")
        # f. 404 en lege wachtrij
        p.controleer(self.client.get("/dossier/bestaat-niet").status_code == 404 and "Pagina niet gevonden" in self.client.get("/dossier/bestaat-niet").get_data(as_text=True), "onbekend dossier geeft een nette 404-pagina")
        p.controleer("wachtrij is leeg" in self.client.post("/analyseer", follow_redirects=True).get_data(as_text=True), "analyseren met lege wachtrij geeft een nette melding")
        return p

    def poort_9_eindcontrole(self) -> Poort:
        p = Poort(9, "Eindcontrole")
        data9 = self.map / "data_eindcontrole"
        app9 = create_app({"DATA_MAP": data9, "TESTING": True, "SECRET_KEY": "gauntlet9", "JEV_TRANSPORT": None})
        c9 = app9.test_client()
        stappen = {}
        r = self.upload("tomaat_gezond_dag1.jpg", "Eindcontrole", "", client=c9)
        stappen["upload_foto"] = r.status_code
        r = self.upload("kasrondgang_kort.mov", "Eindcontrole", "KAP1-RIJ1-VAK1", client=c9)
        stappen["upload_video"] = r.status_code
        p.controleer(len(self.wachtrij(c9)) == 3, "upload foto + video: 3 items in de wachtrij")
        r = c9.post("/analyseer", follow_redirects=True)
        stappen["analyseer"] = r.status_code
        recs = self.alle_records(data9)
        p.controleer(r.status_code == 200 and len(recs) == 3 and all("antwoorden" in (x.get("jev") or {}) for x in recs), f"volledige flow: {len(recs)} beelden beoordeeld door Jev zonder fouten")
        d = dossiers.zoek_op_naam(data9, "Eindcontrole")
        paginas = ["/", "/inladen", "/wachtrij", "/dossiers", "/dossiers?soort=tomaat&status=gelogd&locatie=KAP1", "/plattegrond", "/markers"] + ([f"/dossier/{d['plant_id']}"] if d else [])
        engels = {}
        for pad in paginas:
            r = c9.get(pad)
            stappen[pad] = r.status_code
            html = r.get_data(as_text=True)
            tekst = re.sub(r"<[^>]+>", " ", html)
            treffers = [w for w in ENGELSE_WOORDEN if re.search(rf"\b{re.escape(w)}\b", tekst)]
            if treffers:
                engels[pad] = treffers
            p.controleer(r.status_code == 200 and 'lang="nl"' in html, f"pagina {pad} -> {r.status_code}, lang=nl")
        p.controleer(not engels, f"geen Engelse UI-teksten gevonden ({'; '.join(f'{k}: {v}' for k, v in engels.items()) or 'schoon'})")
        r = c9.post("/markers/pdf", data={"kap": "1", "rij_van": "1", "rij_tot": "2"})
        p.controleer(r.status_code == 200 and r.data.startswith(b"%PDF"), "marker-PDF via de UI-flow")
        for naam, dm in (("hoofdrun", self.data_map), ("eindcontrole", data9)):
            log = (dm / "logs" / "kasscan.log").read_text(encoding="utf-8")
            vuil = [regel for regel in log.splitlines() if " ERROR " in regel or " CRITICAL " in regel or "Traceback" in regel]
            p.controleer(not vuil, f"applicatielog {naam} is schoon ({len(log.splitlines())} regels, {len(vuil)} fout/traceback-regels)")
            self.schrijf(9, f"kasscan_{naam}.log", log)
        p.noteer("bewijs: " + self.schrijf(9, "stappen.json", stappen))
        if d:
            html = c9.get(f"/dossier/{d['plant_id']}").get_data(as_text=True)
            p.noteer("bewijs: " + self.schrijf(9, "dossier_eindcontrole.html", html))
        return p

    # ---------------------------------------------------------------- uitvoering
    def draai(self) -> list[Poort]:
        for fn in (self.poort_1_inladen, self.poort_2_features, self.poort_3_soort, self.poort_4_gezondheid, self.poort_5_logging, self.poort_6_positie, self.poort_7_markers, self.poort_8_robuustheid, self.poort_9_eindcontrole):
            nummer = int(fn.__name__.split("_")[1])
            try:
                poort = fn()
            except Exception:  # noqa: BLE001 - een crash in de gauntlet zelf is een FAIL met traceback als bewijs
                poort = Poort(nummer, fn.__name__)
                poort.controleer(False, "de poort crashte: " + traceback.format_exc().strip().splitlines()[-1])
                self.schrijf(nummer, "traceback.txt", traceback.format_exc())
            self.poorten.append(poort)
            print(f"Poort {poort.nummer} {poort.naam}: {'PASS' if poort.geslaagd else 'FAIL'}")
            for regel in poort.fouten:
                print("   ", regel)
        self.sluit()
        return self.poorten

    def schrijf_log(self) -> None:
        tijd = datetime.now().strftime("%Y-%m-%d %H:%M")
        regels = [f"\n## Ronde {self.ronde} — {tijd}\n", "| Poort | Resultaat | Bewijs |", "|---|---|---|"]
        for p in self.poorten:
            bewijs = "<br>".join((p.fouten + p.bewijs)).replace("|", "\\|")
            regels.append(f"| {p.nummer} {p.naam} | {'PASS' if p.geslaagd else 'FAIL'} | {bewijs} |")
        falend = [p for p in self.poorten if not p.geslaagd]
        if falend:
            regels.append(f"\n**Laagst genummerde falende poort:** {falend[0].nummer} ({falend[0].naam}). Falende poorten: {', '.join(str(p.nummer) for p in falend)}.")
        else:
            regels.append("\n**Alle negen poorten PASS.**")
        regels.append(f"\nBewijsmap: `{self.rel(self.map)}`\n")
        with open(LOGBESTAND, "a", encoding="utf-8") as f:
            f.write("\n".join(regels))
        (self.map / "resultaat.json").write_text(json.dumps([{"poort": p.nummer, "naam": p.naam, "pass": p.geslaagd, "fouten": p.fouten, "bewijs": p.bewijs} for p in self.poorten], ensure_ascii=False, indent=2), encoding="utf-8")


def _chromium_binaire() -> str | None:
    for patroon in ("/opt/pw-browsers/chromium-*/chrome-linux*/chrome", "/opt/pw-browsers/chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell"):
        treffers = sorted(glob.glob(patroon))
        if treffers:
            return treffers[-1]
    return None


def volgende_ronde() -> int:
    if not LOGBESTAND.exists():
        return 1
    nummers = [int(n) for n in re.findall(r"^## Ronde (\d+)", LOGBESTAND.read_text(encoding="utf-8"), flags=re.M)]
    return (max(nummers) + 1) if nummers else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Draai de volledige KasScan-gauntlet (negen poorten).")
    parser.add_argument("--ronde", type=int, default=None)
    parser.add_argument("--geen-screenshots", action="store_true")
    args = parser.parse_args()
    if not (TESTDATA / "verwacht.json").exists():
        sys.path.insert(0, str(TESTDATA))
        from maak_testset import maak_testset

        maak_testset()
    ronde = args.ronde or volgende_ronde()
    g = Gauntlet(ronde, screenshots=not args.geen_screenshots)
    poorten = g.draai()
    g.schrijf_log()
    print(f"\nRonde {ronde}: {sum(p.geslaagd for p in poorten)}/9 PASS — log in {LOGBESTAND.name}, bewijs in {g.rel(g.map)}")
    sys.exit(0 if all(p.geslaagd for p in poorten) else 1)
