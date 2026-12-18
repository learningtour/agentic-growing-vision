# Plantnotitie (mockup) voor /agenticgrowing/qr

Statische mockup: een mobiel formulier om een foto van een plant te maken of te kiezen en er een aantekening bij te schrijven, plus een tweede scherm met een QR-code die naar het formulier leidt.

| Scherm | Adres |
|---|---|
| Formulier | `https://app.agenticlearning.eu/agenticgrowing/qr/` |
| QR-code | `https://app.agenticlearning.eu/agenticgrowing/qr/#qr` |

Het formulier leest ook `?plant=` en `?positie=` uit de link, bijvoorbeeld `.../qr/?positie=KAP2-RIJ14-VAK3`.

## Online zetten

Upload de inhoud van deze map, met de submap `fonts/`, naar `/agenticgrowing/qr/` op de webserver, naast de bestaande map `simulator/`. Een build-stap is niet nodig.

De pagina laadt niets van buiten (lettertype en QR-bibliotheek staan erbij) en gebruikt geen inline scripts of inline stijlen. Daardoor werkt ze onder de bestaande CSP van app.agenticlearning.eu (`script-src 'self'; style-src 'self'; img-src 'self' data:`). Foto's worden als `data:`-URL getoond, omdat `blob:` daar niet is toegestaan.

Let op: de huidige app op app.agenticlearning.eu geeft op elk onbekend pad een eigen 404-pagina terug. Controleer dus na het uploaden of `/agenticgrowing/qr/` deze map serveert en niet die 404-pagina.

## Herkenning van het toestel

Bij de eerste notitie krijgt het toestel een willekeurig toestel-ID. Dat ID wordt samen met de naam in `localStorage` bewaard (`kasscan.toestel`). Bij een volgend bezoek begroet de app de gebruiker met naam. Er is geen account en geen vingerafdruk van het toestel. De herkenning geldt per browser op één toestel: wist iemand de browsergegevens of gebruikt hij een andere browser, dan vraagt de app opnieuw om een naam.

Notities blijven in deze mockup op het toestel (`kasscan.notities`). In KasScan zouden ze naar de wachtrij en het plantdossier gaan.

## Bestanden

- `index.html`, `stijl.css`, `app.js`: de pagina
- `qrcode.js`: QR-codegenerator van Kazuhiko Arase (MIT, npm `qrcode-generator` 1.4.4)
- `fonts/`: Figtree (SIL OFL 1.1, npm `@fontsource/figtree` 5.1.1)
- `herstel.js`: zet ingevulde velden terug als de Claude-artifactversie herlaadt; doet elders niets
