# Plantnotitie (mockup) voor /agenticgrowing/qr

Statische mockup: een mobiel formulier om een foto van een plant te maken of te kiezen en er een aantekening bij te schrijven, plus een tweede scherm met een QR-code die naar het formulier leidt.

| Scherm | Adres |
|---|---|
| Formulier | `https://app.agenticlearning.eu/agenticgrowing/qr/` |
| QR-code | `https://app.agenticlearning.eu/agenticgrowing/qr/#qr` |

De QR-code bevat een persoonlijke key: `.../qr/?key=8KQ2M7XWPA`. Zie "Key in de QR-link".

Het formulier leest ook `?plant=` en `?positie=` uit de link, bijvoorbeeld `.../qr/?positie=KAP2-RIJ14-VAK3`.

## Online zetten

Upload de inhoud van deze map, met de submap `fonts/`, naar `/agenticgrowing/qr/` op de webserver, naast de bestaande map `simulator/`. Een build-stap is niet nodig.

De pagina laadt niets van buiten (lettertype en QR-bibliotheek staan erbij) en gebruikt geen inline scripts of inline stijlen. Daardoor werkt ze onder de bestaande CSP van app.agenticlearning.eu (`script-src 'self'; style-src 'self'; img-src 'self' data:`). Foto's worden als `data:`-URL getoond, omdat `blob:` daar niet is toegestaan.

Let op: de huidige app op app.agenticlearning.eu geeft op elk onbekend pad een eigen 404-pagina terug. Controleer dus na het uploaden of `/agenticgrowing/qr/` deze map serveert en niet die 404-pagina.

## Assetnummers: een QR-code voor een locatie of machine

Kies op het QR-scherm bij "Code voor" een locatie of machine, vul het assetnummer en de naam in en druk op "Toevoegen". Nummer en naam staan allebei in de link, dus de code werkt op elke telefoon:

| Soort | Link |
|---|---|
| Locatie | `.../qr/?asset=L-0001&positie=KAP2-RIJ14-VAK3` |
| Machine | `.../qr/?asset=M-0001&machine=Klimaatcomputer+kap+2` |

Het scherm stelt het volgende vrije nummer voor (`L-` of `M-`); een eigen nummering mag ook (letters, cijfers, punten en streepjes, hooguit 30 tekens). Bij een locatie staat de plek vast en is de plant optioneel. Bij een machine vraagt het formulier geen plant en toont het kenmerken voor machines. Elke notitie bewaart het asset (veld `asset`: `nummer`, `soort`, `naam`).

Een asset-code bevat geen persoonlijke key, want iedereen scant dezelfde code. De app herkent de persoon dan aan het toestel of aan de laatst gebruikte key. De assetlijst staat in de browser waarin je hem maakt (`kasscan.assets`). Wijzig je een naam, druk de code dan opnieuw af.

## Key in de QR-link

Het QR-scherm maakt een willekeurige key van tien tekens en zet die in de link. Met de knop "Nieuwe key" maak je een code voor de volgende persoon. Een eigen link krijgt geen key.

Het formulier koppelt de naam aan de key (`kasscan.personen`) en bewaart de key bij elke notitie (veld `key`). Scant iemand anders zijn eigen code op hetzelfde toestel, dan herkent de app die persoon. De knop "Niet [naam]?" gaat verder zonder key.

De key is voor herkenning, niet voor beveiliging: wie de link heeft, gebruikt de key. Zonder server is de naam op een nieuw toestel nog niet bekend; de app vraagt die daar één keer opnieuw.

## Herkenning van het toestel

Zonder key in de link geldt dit: bij de eerste notitie krijgt het toestel een willekeurig toestel-ID. Dat ID wordt samen met de naam in `localStorage` bewaard (`kasscan.toestel`). Bij een volgend bezoek begroet de app de gebruiker met naam. Er is geen account en geen vingerafdruk van het toestel. De herkenning geldt per browser op één toestel: na het wissen van de browsergegevens of in een andere browser vraagt de app opnieuw om een naam.

Notities blijven in deze mockup op het toestel (`kasscan.notities`). In KasScan zouden ze naar de wachtrij en het plantdossier gaan.

## Bestanden

- `index.html`, `stijl.css`, `app.js`: de pagina
- `qrcode.js`: QR-codegenerator van Kazuhiko Arase (MIT, npm `qrcode-generator` 1.4.4)
- `fonts/`: Figtree (SIL OFL 1.1, npm `@fontsource/figtree` 5.1.1)
- `herstel.js`: zet ingevulde velden terug als de Claude-artifactversie herlaadt; doet elders niets
