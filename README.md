# KasScan

Beeldanalyse-app voor de glastuinbouw. Een teler laadt foto's (jpg, png, heic) en video's (mp4, mov) uit de kas in; KasScan herkent per beeld het gewas, beoordeelt de gezondheid en bouwt per plant een dossier op met tijdlijn en positie in de kas (kap, rij, vak).

Alle AI-beslissingen lopen via **Jev** (TypeSafe AI) via de officiële Python-SDK. Jev krijgt nooit beelden: Python (OpenCV/Pillow) vertaalt elk beeld naar een JSON-state met meetbare kenmerken, Jev beantwoordt daarover getypeerde vragen (Choice/Noul/Score met betrouwbaarheid), en de code vertaalt de antwoorden naar labels en advies uit een Nederlandstalige adviesbibliotheek.

## Installatie

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # vul TYPESAFE_API_KEY in
python run.py               # http://127.0.0.1:5000
```

`.env`, `.env.*`, `.git/` en andere dotfiles worden nooit gecommit (`.gitignore`) of gedeployed (`.deployignore`, `maak_deploypakket.py`).

## Structuur

| Onderdeel | Bestand |
|---|---|
| Configuratie (gewaslijst, drempels, kasplattegrond, model `jev-1.13.0`) | `kasscan/config.py` |
| Inladen en videoframes (1 per seconde) | `kasscan/inladen.py` |
| Feature-extractie naar JSON-state | `kasscan/features.py` |
| Jev-integratie en drempellogica | `kasscan/jev_client.py` |
| Adviesbibliotheek (sjablonen) | `kasscan/advies.py` |
| Analyseflow per beeld | `kasscan/analyse.py` |
| Plantdossiers (flat files, filters) | `kasscan/dossier.py` |
| Positie: EXIF-GPS, ArUco/QR-markers, plattegrond | `kasscan/positie.py` |
| Markergenerator (PDF) | `kasscan/markers.py` |
| Webinterface (Nederlands) | `kasscan/routes.py`, `kasscan/templates/` |

Gegevens staan als flat files in `data/`: `dossiers/<plant_id>.json`, `media/<plant_id>/`, `wachtrij/`, `logs/kasscan.log`, `markers/`.

## Gauntlet

```bash
pip install -r requirements-gauntlet.txt
python testdata/maak_testset.py      # synthetische testset (wordt ook automatisch gemaakt)
python gauntlet/run_gauntlet.py      # alle negen poorten, bewijs in gauntlet/resultaten/ronde_N
```

Resultaten en beslissingen per ronde staan in `GAUNTLET_LOG.md`. Poort 3 en 4 gebruiken altijd echte Jev-aanroepen.
