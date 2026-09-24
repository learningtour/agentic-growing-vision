"""Jev-integratie (TypeSafe AI, officiële SDK `typesafe-sdk`).

Jev accepteert alleen tekst of JSON-state en genereert geen tekst. Deze module stuurt de
feature-state met alle getypeerde vragen in ÉÉN request naar /v1/systemone en vertaalt de
antwoorden (Choice/Noul/Score met betrouwbaarheden) naar Nederlandse labels via de
configureerbare drempellogica. Er worden nooit beelden of base64 verstuurd.

Contract (SDK 0.7.1, gegenereerd uit de OpenAPI-spec van api.typesafe.ai):
- ChoiceAnswer: choice, confidence (0-1), probabilities {naam: kans}
- NoulAnswer:   noul (kans op 'ja', 0-1)
- ScoreAnswer:  score (verwachte score), confidence, legend {niveau: tekst}, probabilities {niveau: kans}
"""

from __future__ import annotations

import logging

from typesafe_sdk import (
    Choice,
    Noul,
    RetryPolicy,
    Score,
    TypeSafeAPIConnectionError,
    TypeSafeAPIError,
    TypeSafeAPITimeoutError,
    TypeSafeAuthenticationError,
    TypeSafeClient,
    TypeSafeError,
    TypeSafeRateLimitError,
)

log = logging.getLogger("kasscan.jev")

LABEL_GELOGD = "gelogd"
LABEL_CONTROLE = "menselijke controle nodig"
LABEL_ONZEKER = "onzeker"
LABELS_OP_VOLGORDE = [LABEL_GELOGD, LABEL_CONTROLE, LABEL_ONZEKER]

ERNST_NIVEAUS = ["geen", "licht", "matig", "ernstig"]
GEZONDHEID_NIVEAUS = ["kritiek", "slecht", "matig", "goed", "uitstekend"]
ZIEKTECATEGORIEEN = {
    "schimmel": "Schimmelaantasting: witte/grijze poederige vlekken (meeldauw), bruine/grijze rotte plekken met "
    "onregelmatige rand, veel kleine bruine vlekken verspreid over het blad.",
    "virus": "Virusinfectie: mozaïekpatroon van licht- en donkergroen, misvormde/gekrulde bladeren "
    "(lage soliditeit, hoge kartelindex), gele nerfpatronen zonder duidelijke vlekranden.",
    "plaag": "Plaag (insecten/mijten): fijne lichte stippeling, zilverachtige of witte spikkels, "
    "veel zeer kleine vlekjes, plakkerige glans, opgerolde bladpunten.",
    "gebreksverschijnsel": "Gebreksverschijnsel: gelijkmatige vergeling (chlorose) van het blad of tussen de nerven, "
    "vaak in hele zones, weinig scherp begrensde vlekken, lichte plant.",
    "geen": "Geen ziekte: gelijkmatig groen blad zonder noemenswaardige vlekken of verkleuringen.",
}


class JevFout(Exception):
    """Nette, Nederlandstalige fout bij een mislukte Jev-aanroep."""

    def __init__(self, melding: str, soort: str, oorzaak: str | None = None):
        super().__init__(melding)
        self.melding = melding
        self.soort = soort
        self.oorzaak = oorzaak


def bouw_vragen(gewassen: dict[str, str]) -> dict:
    """Alle vragen voor één beeld, getypeerd (Choice / Noul / Score)."""
    return {
        "soort": Choice(
            instructions=(
                "De state bevat meetbare kleur-, vorm- en textuurkenmerken van een foto uit een kas. "
                "Welk gewas is dit het meest waarschijnlijk? Gebruik 'onbekend' als de kenmerken geen "
                "duidelijke plant tonen."
            ),
            criteria=dict(gewassen),
        ),
        "ziekte_aanwezig": Noul(
            instructions="Wijzen de vlekken, verkleuringen en textuurkenmerken op een ziekte, plaag of gebrek?",
            criteria={
                "true": "Er zijn gele, bruine of witte vlekken of afwijkende verkleuringen op het blad die op een aantasting wijzen.",
                "false": "Het blad is overwegend gelijkmatig groen zonder noemenswaardige vlekken.",
            },
        ),
        "ziektecategorie": Choice(
            instructions="In welke categorie valt de aantasting het beste? Kies 'geen' als er geen aantasting is.",
            criteria=dict(ZIEKTECATEGORIEEN),
        ),
        "ernst": Score(
            instructions="Hoe ernstig is de aantasting, gelet op het aandeel aangetast blad en het aantal vlekken?",
            criteria=[
                "geen: geen aantasting zichtbaar",
                "licht: enkele kleine vlekken, minder dan circa 5% van het blad",
                "matig: meerdere vlekken, circa 5 tot 20% van het blad",
                "ernstig: grote of talrijke vlekken, meer dan circa 20% van het blad of grote necrose",
            ],
        ),
        "groeiachterstand": Noul(
            instructions=(
                "Heeft de plant groeiachterstand? Let op lage plantbedekking, kleine bbox en de groeimaat "
                "t.o.v. eerdere beelden (verhouding onder 1 bij meerdere dagen is achterstand)."
            ),
            criteria={
                "true": "De plant is klein voor het gewas of groeit niet of nauwelijks ten opzichte van eerdere beelden.",
                "false": "De plant is normaal ontwikkeld of groeit ten opzichte van eerdere beelden.",
            },
        ),
        "gezondheid": Score(
            instructions="Wat is de algehele gezondheid van de plant (0 = kritiek, 4 = uitstekend)?",
            criteria=[
                "kritiek: zware aantasting of afstervend blad, vrijwel geen gezond groen",
                "slecht: grote aantasting of sterke vergeling, duidelijke groeiproblemen",
                "matig: zichtbare aantasting of verkleuring maar overwegend vitaal blad",
                "goed: overwegend gezond groen blad met hooguit kleine afwijkingen",
                "uitstekend: gelijkmatig krachtig groen, geen vlekken, goede bedekking en groei",
            ],
        ),
    }


def bepaal_label(betrouwbaarheid: float, drempel_hoog: float, drempel_laag: float) -> str:
    """Drempellogica: hoog -> gelogd, midden -> menselijke controle nodig, laag -> onzeker."""
    if betrouwbaarheid >= drempel_hoog:
        return LABEL_GELOGD
    if betrouwbaarheid >= drempel_laag:
        return LABEL_CONTROLE
    return LABEL_ONZEKER


def _noul_betrouwbaarheid(kans_ja: float) -> float:
    """Voor een Noul is de zekerheid de afstand tot 0,5 (0,5 = volstrekt onzeker)."""
    return round(abs(2.0 * kans_ja - 1.0), 4)


def vertaal_antwoorden(resp, drempel_hoog: float, drempel_laag: float) -> dict:
    """Zet een SystemOneResponse om naar een JSON-serialiseerbaar, Nederlands uitkomstenwoordenboek."""
    antwoorden: dict[str, dict] = {}
    for naam, antwoord in resp.answers.items():
        if antwoord.type == "choice":
            betr = float(antwoord.confidence)
            antwoorden[naam] = {
                "type": "choice",
                "waarde": antwoord.choice,
                "betrouwbaarheid": round(betr, 4),
                "kansen": {k: round(float(v), 4) for k, v in antwoord.probabilities.items()},
            }
        elif antwoord.type == "noul":
            kans_ja = float(antwoord.noul)
            betr = _noul_betrouwbaarheid(kans_ja)
            antwoorden[naam] = {"type": "noul", "waarde": kans_ja >= 0.5, "kans_ja": round(kans_ja, 4), "betrouwbaarheid": betr}
        elif antwoord.type == "score":
            betr = float(antwoord.confidence)
            kansen = {int(k): float(v) for k, v in antwoord.probabilities.items()}
            niveau = max(kansen, key=kansen.get) if kansen else int(round(antwoord.score))
            niveaus = ERNST_NIVEAUS if naam == "ernst" else GEZONDHEID_NIVEAUS if naam == "gezondheid" else None
            legenda = {int(k): str(v) for k, v in antwoord.legend.items()}
            if niveaus and 0 <= niveau < len(niveaus):
                waarde = niveaus[niveau]
            else:
                waarde = legenda.get(niveau, str(niveau)).split(":")[0]
            antwoorden[naam] = {
                "type": "score",
                "waarde": waarde,
                "niveau": niveau,
                "score": round(float(antwoord.score), 3),
                "betrouwbaarheid": round(betr, 4),
                "kansen": {(niveaus[k] if niveaus and 0 <= k < len(niveaus) else str(k)): round(v, 4) for k, v in kansen.items()},
            }
        else:  # pragma: no cover - toekomstige antwoordtypen
            continue
        antwoorden[naam]["label"] = bepaal_label(antwoorden[naam]["betrouwbaarheid"], drempel_hoog, drempel_laag)

    # Overkoepelende status = het minst zekere label van alle antwoorden
    labels = [a["label"] for a in antwoorden.values()]
    status = max(labels, key=LABELS_OP_VOLGORDE.index) if labels else LABEL_ONZEKER
    usage = getattr(resp, "usage", None)
    try:
        request_id = resp.request_id
    except TypeSafeError:
        request_id = None
    return {
        "model": resp.model,
        "request_id": request_id,
        "tokens": {
            "invoer": getattr(usage, "input_tokens", None),
            "uitvoer": getattr(usage, "output_tokens", None),
        },
        "antwoorden": antwoorden,
        "status": status,
        "drempels": {"hoog": drempel_hoog, "laag": drempel_laag},
    }


def controleer_volledigheid(uitkomsten: dict) -> list[str]:
    """Welke van de verplichte vragen ontbreken in het antwoord? (lege lijst = volledig)"""
    verplicht = ["soort", "ziekte_aanwezig", "ziektecategorie", "ernst", "groeiachterstand", "gezondheid"]
    return [v for v in verplicht if v not in uitkomsten.get("antwoorden", {})]


def beoordeel_state(state: dict, config) -> dict:
    """Stuur de state in één request naar Jev en vertaal het antwoord. Gooit JevFout bij problemen."""
    api_key = config.get("TYPESAFE_API_KEY") or __import__("os").environ.get("TYPESAFE_API_KEY", "")
    if not api_key.strip():
        raise JevFout(
            "Er is geen Jev-API-sleutel ingesteld. Zet TYPESAFE_API_KEY in het .env-bestand.", "configuratie"
        )
    model = config["JEV_MODEL"]
    vragen = bouw_vragen(config["GEWASSEN"])
    retry = RetryPolicy(max_retries=int(config.get("JEV_MAX_RETRIES", 1)), timeout=float(config.get("JEV_RETRY_BUDGET_S", 45)))
    try:
        with TypeSafeClient(
            api_key=api_key,
            model=model,
            timeout=float(config["JEV_TIMEOUT_S"]),
            retry=retry,
            transport=config.get("JEV_TRANSPORT"),
        ) as client:
            resp = client.system_one(state=state, questions=vragen, model=model)
    except TypeSafeAPITimeoutError as fout:
        log.warning("Jev time-out (model %s): %s", model, fout)
        raise JevFout(
            "De AI-beoordeling duurde te lang en is afgebroken (time-out). Het beeld is bewaard; probeer het later opnieuw.",
            "timeout",
            str(fout),
        ) from fout
    except TypeSafeAuthenticationError as fout:
        log.warning("Jev authenticatiefout: %s", fout)
        raise JevFout("De Jev-API-sleutel is ongeldig of verlopen. Controleer TYPESAFE_API_KEY in .env.", "authenticatie", str(fout)) from fout
    except TypeSafeRateLimitError as fout:
        log.warning("Jev limiet bereikt: %s", fout)
        raise JevFout("De Jev-dienst heeft de aanvraaglimiet bereikt. Wacht even en probeer opnieuw.", "limiet", str(fout)) from fout
    except TypeSafeAPIConnectionError as fout:
        log.warning("Jev verbindingsfout: %s", fout)
        raise JevFout(
            "Er kon geen verbinding worden gemaakt met de Jev-dienst (api.typesafe.ai). Controleer de netwerkverbinding.",
            "verbinding",
            str(fout),
        ) from fout
    except TypeSafeAPIError as fout:
        log.warning("Jev API-fout: %s", fout)
        raise JevFout(f"De Jev-dienst gaf een foutmelding (HTTP {fout.status}). Het beeld is bewaard zonder AI-beoordeling.", "api", str(fout)) from fout
    except TypeSafeError as fout:
        log.warning("Jev SDK-fout: %s", fout)
        raise JevFout("De aanvraag aan Jev kon niet worden opgesteld of verwerkt.", "sdk", str(fout)) from fout

    uitkomsten = vertaal_antwoorden(resp, float(config["DREMPEL_HOOG"]), float(config["DREMPEL_LAAG"]))
    ontbrekend = controleer_volledigheid(uitkomsten)
    if ontbrekend:
        raise JevFout(f"Het Jev-antwoord was onvolledig (ontbrekend: {', '.join(ontbrekend)}).", "onvolledig")
    log.info("Jev-beoordeling ontvangen (model %s, request %s, status %s)", uitkomsten["model"], uitkomsten["request_id"], uitkomsten["status"])
    return uitkomsten
