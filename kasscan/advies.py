"""Nederlandstalige adviesbibliotheek.

Alle adviesteksten zijn sjablonen in code. Jev genereert geen tekst; deze module vertaalt
de getypeerde Jev-uitkomsten (ziektecategorie, ernst, groeiachterstand, gezondheid, status)
naar een advies met kop, acties en toelichting.
"""

from __future__ import annotations

from kasscan.jev_client import LABEL_CONTROLE, LABEL_ONZEKER

# Advies per ziektecategorie en ernstniveau (geen / licht / matig / ernstig)
ADVIES_PER_CATEGORIE: dict[str, dict[str, dict]] = {
    "schimmel": {
        "licht": {
            "kop": "Lichte schimmelaantasting",
            "acties": [
                "Verwijder aangetaste bladeren en voer ze af buiten de kas.",
                "Verlaag de luchtvochtigheid: verhoog de ventilatie en voorkom natslaan van het gewas.",
                "Controleer de omliggende planten in dezelfde rij binnen 2 dagen.",
            ],
        },
        "matig": {
            "kop": "Matige schimmelaantasting",
            "acties": [
                "Verwijder aangetaste plantdelen direct en ontsmet gereedschap.",
                "Overweeg een toegelaten fungicide of biologisch middel volgens het spuitschema.",
                "Verhoog de ventilatie en beperk bladnat; controleer het klimaatregime van deze kap.",
                "Markeer de plant voor dagelijkse controle.",
            ],
        },
        "ernstig": {
            "kop": "Ernstige schimmelaantasting",
            "acties": [
                "Isoleer of verwijder de plant om verspreiding naar de rij te voorkomen.",
                "Behandel de omliggende planten preventief volgens het gewasbeschermingsplan.",
                "Meld de vondst aan de teeltverantwoordelijke en controleer de hele kap.",
            ],
        },
    },
    "virus": {
        "licht": {
            "kop": "Mogelijke virussymptomen (licht)",
            "acties": [
                "Laat de plant met rust en raak andere planten pas aan na handen wassen.",
                "Controleer op vectoren zoals bladluis, trips of witte vlieg.",
                "Plan een laboratoriumtest als de symptomen binnen een week toenemen.",
            ],
        },
        "matig": {
            "kop": "Virussymptomen (matig)",
            "acties": [
                "Verwijder de plant in een afgesloten zak om verspreiding via handen en gereedschap te voorkomen.",
                "Bestrijd de vectoren (bladluis, trips, witte vlieg) in deze rij.",
                "Laat een virustest uitvoeren om het virus te bepalen.",
            ],
        },
        "ernstig": {
            "kop": "Ernstige virussymptomen",
            "acties": [
                "Verwijder de plant en de directe buurplanten en voer ze afgesloten af.",
                "Voer strikte hygiëne in voor deze kap: handschoenen, ontsmetting van gereedschap.",
                "Laat een virustest uitvoeren en informeer de teeltadviseur.",
            ],
        },
    },
    "plaag": {
        "licht": {
            "kop": "Beginnende plaagdruk",
            "acties": [
                "Hang of controleer vangplaten in deze rij en tel de plaagdieren.",
                "Zet of versterk biologische bestrijders (bijv. roofmijten of sluipwespen) in.",
                "Controleer de onderkant van de bladeren op eitjes en larven.",
            ],
        },
        "matig": {
            "kop": "Matige plaagdruk",
            "acties": [
                "Verhoog de inzet van biologische bestrijders of pas een selectief middel toe.",
                "Verwijder zwaar aangetaste bladeren.",
                "Controleer de buurplanten en pas de scoutingfrequentie aan naar twee keer per week.",
            ],
        },
        "ernstig": {
            "kop": "Ernstige plaagaantasting",
            "acties": [
                "Behandel de rij direct volgens het gewasbeschermingsplan.",
                "Verwijder sterk aangetaste planten om de bron te beperken.",
                "Evalueer de biologische bestrijding in deze kap met de adviseur.",
            ],
        },
    },
    "gebreksverschijnsel": {
        "licht": {
            "kop": "Licht gebreksverschijnsel",
            "acties": [
                "Controleer de EC en pH van het gietwater en de drain.",
                "Vergelijk de vergeling met de bemestingsanalyse (stikstof, magnesium, ijzer).",
                "Herhaal de opname over 3 tot 5 dagen om de ontwikkeling te volgen.",
            ],
        },
        "matig": {
            "kop": "Matig gebreksverschijnsel",
            "acties": [
                "Laat een gewas- of substraatanalyse uitvoeren.",
                "Pas de voedingsoplossing aan op basis van de analyse.",
                "Controleer de wortelzone op verdichting, verzouting of wateroverlast.",
            ],
        },
        "ernstig": {
            "kop": "Ernstig gebreksverschijnsel",
            "acties": [
                "Stop met de huidige voedingsoplossing en spoel het substraat indien nodig door.",
                "Vraag direct een analyse aan en betrek de bemestingsadviseur.",
                "Controleer de watergift en het wortelgestel van de plant.",
            ],
        },
    },
}

ADVIES_GEEN_ZIEKTE = {
    "kop": "Geen aantasting vastgesteld",
    "acties": ["Ga door met de reguliere teeltcontrole.", "Leg de volgende opname over ongeveer een week vast voor de tijdlijn."],
}

ADVIES_GROEIACHTERSTAND = [
    "Vergelijk de plant met de buurplanten en controleer de watergift en voeding in dit vak.",
    "Controleer het wortelgestel en de substraattemperatuur.",
    "Overweeg de plant te vervangen als de achterstand na een week aanhoudt.",
]

TOELICHTING_GEZONDHEID = {
    "uitstekend": "De plant oogt krachtig en gelijkmatig groen.",
    "goed": "De plant is overwegend gezond met hooguit kleine afwijkingen.",
    "matig": "De plant vertoont zichtbare afwijkingen maar is nog vitaal.",
    "slecht": "De plant is duidelijk verzwakt; snel ingrijpen is nodig.",
    "kritiek": "De plant is in kritieke toestand; overweeg verwijdering.",
}

TIPS_PER_SOORT = {
    "tomaat": "Tomaat: let extra op Botrytis bij hoge luchtvochtigheid en op magnesiumgebrek in de onderste bladeren.",
    "komkommer": "Komkommer: meeldauw en spint komen snel op; houd de luchtvochtigheid en de spintdruk in de gaten.",
    "paprika": "Paprika: controleer op trips en op neusrot bij onregelmatige watergift.",
    "aubergine": "Aubergine: gevoelig voor spint en witte vlieg; controleer de bladonderzijde.",
    "gerbera": "Gerbera: gevoelig voor meeldauw en mineervlieg; houd het blad droog.",
    "onbekend": "Gewas onbekend: laat de soort bevestigen door een medewerker voordat u behandelt.",
}

BOODSCHAP_STATUS = {
    LABEL_CONTROLE: "Menselijke controle nodig: de AI-beoordeling is niet zeker genoeg om automatisch te loggen. Bekijk het beeld zelf.",
    LABEL_ONZEKER: "Onzekere beoordeling: de kenmerken zijn niet eenduidig. Maak een scherpere foto van dichterbij en beoordeel de plant zelf.",
}


def stel_advies_samen(uitkomsten: dict) -> dict:
    """Bouw het advies uit de Jev-uitkomsten met de sjablonen hierboven."""
    a = uitkomsten["antwoorden"]
    ziekte = bool(a["ziekte_aanwezig"]["waarde"])
    categorie = a["ziektecategorie"]["waarde"]
    ernst = a["ernst"]["waarde"]
    groeiachterstand = bool(a["groeiachterstand"]["waarde"])
    gezondheid = a["gezondheid"]["waarde"]
    soort = a["soort"]["waarde"]

    if not ziekte or categorie == "geen" or ernst == "geen":
        basis = ADVIES_GEEN_ZIEKTE
        sleutel = "geen"
    else:
        basis = ADVIES_PER_CATEGORIE.get(categorie, {}).get(ernst) or ADVIES_PER_CATEGORIE[categorie]["licht"]
        sleutel = f"{categorie}/{ernst}"

    acties = list(basis["acties"])
    if groeiachterstand:
        acties.extend(ADVIES_GROEIACHTERSTAND)

    toelichting = [TOELICHTING_GEZONDHEID.get(gezondheid, ""), TIPS_PER_SOORT.get(soort, TIPS_PER_SOORT["onbekend"])]
    status = uitkomsten.get("status")
    if status in BOODSCHAP_STATUS:
        toelichting.insert(0, BOODSCHAP_STATUS[status])

    return {
        "sleutel": sleutel,
        "kop": basis["kop"] + (" met groeiachterstand" if groeiachterstand else ""),
        "acties": acties,
        "toelichting": " ".join(t for t in toelichting if t),
    }
