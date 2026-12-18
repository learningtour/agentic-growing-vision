/* KasScan plantnotitie: formulier (foto + aantekening) en QR-scherm.
   Geen inline scripts of stijlen, zodat de pagina ook onder een strikte CSP draait
   (script-src 'self'; style-src 'self'; img-src 'self' data:). */
{
  const APP_URL = "https://app.agenticlearning.eu/agenticgrowing/qr/";
  const SLEUTEL = { toestel: "kasscan.toestel", notities: "kasscan.notities", doel: "kasscan.qrdoel", personen: "kasscan.personen", qrkey: "kasscan.qrkey", assets: "kasscan.assets" };
  const KENMERKEN = [
    ["gezond", "Gezond", false],
    ["bloei", "Bloei", false],
    ["vruchtzetting", "Vruchtzetting", false],
    ["oogstklaar", "Oogstklaar", false],
    ["gele-bladeren", "Gele bladeren", true],
    ["vlekken", "Vlekken", true],
    ["plaag", "Plaag of insecten", true],
    ["verwelkt", "Verwelkt", true],
  ];
  const MACHINEKENMERKEN = [
    ["werkt", "Werkt goed", false],
    ["onderhoud", "Onderhoud nodig", true],
    ["storing", "Storing", true],
    ["lekkage", "Lekkage", true],
    ["vuil", "Vuil of verstopt", true],
    ["geluid", "Vreemd geluid", true],
    ["beschadigd", "Beschadigd", true],
  ];

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lees = (k, standaard) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : standaard; } catch { return standaard; } };
  const schrijf = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } };
  const nieuwId = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2)).replace(/-/g, "").slice(0, 12);
  // Key in de QR-link: willekeurig, zonder naam erin. Letters en cijfers die op elkaar lijken (I, O, 0, 1) doen niet mee.
  const KEYTEKENS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const nieuweKey = () => [...crypto.getRandomValues(new Uint8Array(10))].map((b) => KEYTEKENS[b % KEYTEKENS.length]).join("");
  const geldigeKey = (k) => typeof k === "string" && /^[A-Za-z0-9_-]{6,40}$/.test(k);
  const tijd = (iso) => new Date(iso).toLocaleString("nl-NL", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const datum = (iso) => new Date(iso).toLocaleDateString("nl-NL", { day: "numeric", month: "long", year: "numeric" });

  let toestel = lees(SLEUTEL.toestel, null);
  let notities = lees(SLEUTEL.notities, []);
  let personen = lees(SLEUTEL.personen, {}); // per key: { naam, sinds }
  const params = new URLSearchParams(location.search);
  // De key uit de link gaat voor; zonder key in de link telt de laatst gebruikte key op dit toestel.
  let key = geldigeKey(params.get("key")) ? params.get("key") : toestel?.key || null;
  const persoon = () => (key ? (Object.hasOwn(personen, key) ? personen[key] : null) : toestel);

  /* Asset uit de QR-link: ?asset=L-0001&positie=KAP2-RIJ14-VAK3 (locatie) of ?asset=M-0001&machine=Klimaatcomputer (machine).
     Nummer en naam staan allebei in de link, dus een code werkt op elke telefoon zonder assetlijst. */
  const ASSETNUMMER = /^[A-Z0-9][A-Z0-9._-]{0,29}$/;
  const nettePlek = (s) => (/^KAP\d+(-RIJ\d+(-VAK\d+)?)?$/i.test(s) ? s.toUpperCase() : s);
  const uitLink = (naam) => (params.get(naam) || "").trim().slice(0, 60);
  function leesAsset() {
    const nummer = uitLink("asset").toUpperCase();
    if (!ASSETNUMMER.test(nummer)) return null;
    return uitLink("machine")
      ? { nummer, soort: "machine", naam: uitLink("machine") }
      : { nummer, soort: "locatie", naam: nettePlek(uitLink("positie")) };
  }
  const asset = leesAsset();
  const isMachine = asset?.soort === "machine";
  const soortnaam = (soort) => (soort === "machine" ? "Machine" : "Locatie");
  let foto = null; // { volledig: dataURL, duim: dataURL }
  let wisselNaam = false;

  /* ---------- Herkenning aan de key uit de QR-link, anders aan dit toestel ---------- */
  function tekenWie() {
    const wie = persoon();
    const bekend = wie && wie.naam && !wisselNaam;
    const aantal = notities.filter((n) => (key ? n.key === key : !n.key && n.toestel === toestel?.id)).length;
    $("wie").innerHTML = bekend
      ? `<div class="welkom"><div><strong>Welkom terug, ${esc(wie.naam)}</strong><div class="meta"><span class="toestel">${key && key === params.get("key") ? "Herkend aan je QR-code" : "Dit toestel is herkend"}</span> · ${aantal} ${aantal === 1 ? "notitie" : "notities"} · sinds ${esc(datum(wie.sinds))}</div></div>
         <button type="button" class="knop stil" id="nietik">Niet ${esc(wie.naam)}?</button></div>`
      : `<label>Je naam
           <input type="text" id="naam" name="naam" autocomplete="name" placeholder="Voornaam" value="">
         </label>
         <p class="uitleg">${key ? "De app koppelt je naam op dit toestel aan jouw QR-code." : "De app onthoudt je naam op dit toestel."} Scan je later opnieuw, dan word je herkend.</p>`;
    $("nietik")?.addEventListener("click", () => { key = null; wisselNaam = true; tekenWie(); $("naam").focus(); }); // de key hoort bij een ander: ga zonder key verder
  }

  /* ---------- Formulier ---------- */
  if (asset) {
    $("asset").hidden = false;
    $("asset").innerHTML = `<span>${soortnaam(asset.soort)} ${esc(asset.nummer)}</span>${asset.naam ? `<strong>${esc(asset.naam)}</strong>` : ""}`;
    $("plantoptie").hidden = false;
    $("plekveld").hidden = !!asset.naam;
    $("tweeluik").classList.toggle("enkel", !!asset.naam);
    $("tweeluik").hidden = isMachine;
  }
  if (isMachine) {
    $("formtitel").textContent = "Machinenotitie";
    $("formsub").textContent = "Foto en aantekening van één machine, direct vanuit de kas.";
    $("fotohint").textContent = "Hele machine of het onderdeel dat opvalt";
    $("notitie").placeholder = "Bijv. pomp maakt geluid bij het opstarten, filter is vuil.";
  }
  $("chips").innerHTML = (isMachine ? MACHINEKENMERKEN : KENMERKEN).map(([id, tekst, zorg]) =>
    `<label><input type="checkbox" id="tag-${id}" name="kenmerk" value="${id}"${zorg ? ' class="zorg"' : ""}><span>${tekst}</span></label>`).join("");

  function tekenPlantlijst() {
    const namen = [...new Set(notities.map((n) => n.plant).filter(Boolean))].slice(0, 20);
    $("plantlijst").innerHTML = namen.map((n) => `<option value="${esc(n)}"></option>`).join("");
  }

  if (params.get("plant")) $("plant").value = params.get("plant");
  if (params.get("positie")) $("positie").value = params.get("positie").toUpperCase();

  function laadBeeld(src) {
    return new Promise((ok, mis) => { const img = new Image(); img.onload = () => ok(img); img.onerror = mis; img.src = src; });
  }
  function verklein(img, max, kwaliteit) {
    const schaal = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const c = document.createElement("canvas");
    c.width = Math.round(img.naturalWidth * schaal);
    c.height = Math.round(img.naturalHeight * schaal);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", kwaliteit);
  }

  $("foto").addEventListener("change", (e) => {
    const bestand = e.target.files && e.target.files[0];
    if (!bestand) return;
    const lezer = new FileReader();
    lezer.onload = async () => {
      try {
        const img = await laadBeeld(lezer.result);
        foto = { volledig: verklein(img, 1280, 0.82), duim: verklein(img, 360, 0.7) };
        $("voorbeeld").src = foto.volledig;
        $("voorbeeld").hidden = false;
        $("fotowissel").hidden = false;
        $("fotoleeg").hidden = true;
        $("fotovak").classList.add("gevuld");
        $("fout").hidden = true;
      } catch {
        toonFout("Deze foto kan de browser niet openen. Kies een JPG- of PNG-foto.");
      }
    };
    lezer.readAsDataURL(bestand);
  });

  function toonFout(tekst) { $("fout").textContent = tekst; $("fout").hidden = false; }

  function resetFormulier() {
    $("notitieform").reset();
    foto = null;
    $("voorbeeld").hidden = true;
    $("voorbeeld").removeAttribute("src");
    $("fotowissel").hidden = true;
    $("fotoleeg").hidden = false;
    $("fotovak").classList.remove("gevuld");
    $("fout").hidden = true;
  }

  $("notitieform").addEventListener("submit", (e) => {
    e.preventDefault();
    const naamVeld = $("naam");
    const naam = naamVeld ? naamVeld.value.trim() : persoon().naam;
    const plant = isMachine ? "" : $("plant").value.trim();
    const positie = isMachine ? "" : asset?.naam || $("positie").value.trim().toUpperCase();
    const kenmerken = [...document.querySelectorAll('input[name=kenmerk]:checked')].map((i) => i.value);
    const tekst = $("notitie").value.trim();

    if (naamVeld && !naam) { toonFout("Vul je naam in, dan weet het dossier van wie de notitie is."); naamVeld.focus(); return; }
    if (!foto) { toonFout(asset ? "Maak of kies eerst een foto." : "Maak of kies eerst een foto van de plant."); $("foto").focus(); return; }
    if (!plant && !asset) { toonFout("Welke plant is het? Vul een naam of nummer in."); $("plant").focus(); return; }
    if (!kenmerken.length && !tekst) { toonFout("Tik aan wat je ziet of schrijf een korte aantekening."); $("notitie").focus(); return; }

    if (!toestel) toestel = { id: nieuwId(), naam, sinds: new Date().toISOString() };
    toestel.naam = naam;
    toestel.key = key;
    if (key) {
      personen[key] = { naam, sinds: persoon()?.sinds || new Date().toISOString() };
      schrijf(SLEUTEL.personen, personen);
    }
    wisselNaam = false;
    schrijf(SLEUTEL.toestel, toestel);

    const notitie = { id: nieuwId(), tijd: new Date().toISOString(), toestel: toestel.id, key, door: naam, asset, plant, positie, kenmerken, tekst, duim: foto.duim };
    notities.unshift(notitie);
    if (!schrijf(SLEUTEL.notities, notities)) {
      notitie.duim = null; // opslag vol: bewaar de notitie zonder foto
      schrijf(SLEUTEL.notities, notities);
    }

    const volledig = foto.volledig;
    resetFormulier();
    $("notitieform").hidden = true;
    $("bevestiging").hidden = false;
    $("bevestiging").innerHTML = `<h2>Opgeslagen</h2>
      <img src="${volledig}" alt="Foto bij de notitie">
      <p><strong>${esc(titelVan(notitie))}</strong>${plekVan(notitie)}<br>Notitie van ${esc(naam)}, ${esc(tijd(notitie.tijd))}</p>
      ${pillen(kenmerken)}${tekst ? `<p>${esc(tekst)}</p>` : ""}
      <button type="button" class="knop" id="volgende">${asset ? "Nieuwe notitie" : "Volgende plant"}</button>`;
    $("volgende").addEventListener("click", () => {
      $("bevestiging").hidden = true;
      $("notitieform").hidden = false;
      tekenWie();
      $(isMachine ? "foto" : "plant").focus();
    });
    tekenWie();
    tekenLijst();
    tekenPlantlijst();
    $("bevestiging").scrollIntoView({ block: "start" });
  });

  /* ---------- Lijst van notities op dit toestel ---------- */
  const labelVan = Object.fromEntries([...KENMERKEN, ...MACHINEKENMERKEN].map(([id, tekst, zorg]) => [id, { tekst, zorg }]));
  const titelVan = (n) => n.plant || n.asset?.naam || n.positie || n.asset?.nummer || "Notitie";
  const plekVan = (n) => [n.positie !== titelVan(n) && n.positie, n.asset && `${soortnaam(n.asset.soort)} ${n.asset.nummer}`].filter(Boolean).map((s) => " · " + esc(s)).join("");
  function pillen(lijst) {
    if (!lijst?.length) return "";
    return `<div class="pillen">${lijst.map((k) => `<span class="pil${labelVan[k]?.zorg ? " zorg" : ""}">${esc(labelVan[k]?.tekst || k)}</span>`).join("")}</div>`;
  }
  function tekenLijst() {
    if (!notities.length) {
      $("lijst").innerHTML = `<p class="leeg">Nog geen notities op dit toestel. Je eerste notitie verschijnt hier, met foto.</p>`;
      return;
    }
    $("lijst").innerHTML = `<ul class="notities">${notities.map((n) => `
      <li class="notitie">
        ${n.duim ? `<img src="${n.duim}" alt="Foto van ${esc(titelVan(n))}">` : `<img alt="">`}
        <div>
          <h3>${esc(titelVan(n))}</h3>
          <div class="meta">${esc(tijd(n.tijd))}${plekVan(n)} · ${esc(n.door)}</div>
          ${pillen(n.kenmerken)}
          ${n.tekst ? `<p>${esc(n.tekst)}</p>` : ""}
          <div class="acties"><button type="button" data-wis="${esc(n.id)}">Verwijderen</button></div>
        </div>
      </li>`).join("")}</ul>`;
  }
  let laatstGewist = null;
  $("lijst").addEventListener("click", (e) => {
    const id = e.target.closest("[data-wis]")?.dataset.wis;
    if (!id) return;
    const i = notities.findIndex((n) => n.id === id);
    if (i < 0) return;
    laatstGewist = { notitie: notities[i], plek: i };
    notities.splice(i, 1);
    schrijf(SLEUTEL.notities, notities);
    tekenLijst(); tekenWie(); tekenPlantlijst();
    toast("Notitie verwijderd", "Ongedaan maken", () => {
      if (!laatstGewist) return;
      notities.splice(laatstGewist.plek, 0, laatstGewist.notitie);
      laatstGewist = null;
      schrijf(SLEUTEL.notities, notities);
      tekenLijst(); tekenWie(); tekenPlantlijst();
    });
  });

  let toastTimer;
  function toast(tekst, knop, actie) {
    const t = $("toast");
    t.innerHTML = `<span>${esc(tekst)}</span>${knop ? `<button type="button">${esc(knop)}</button>` : ""}`;
    t.hidden = false;
    if (knop) t.querySelector("button").addEventListener("click", () => { actie(); t.hidden = true; });
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 6000);
  }

  /* ---------- QR-scherm ---------- */
  let doel = lees(SLEUTEL.doel, { soort: "app", eigen: "" });
  const geldig = (u) => /^https?:\/\/\S+$/i.test(u);
  let qrkey = lees(SLEUTEL.qrkey, null);
  if (!geldigeKey(qrkey)) { qrkey = nieuweKey(); schrijf(SLEUTEL.qrkey, qrkey); }
  const eigenLink = () => doel.soort === "eigen" && geldig(doel.eigen);
  let assets = lees(SLEUTEL.assets, []); // { nummer, soort: "locatie" | "machine", naam }
  const voorAsset = () => doel.soort === "locatie" || doel.soort === "machine";
  const assetsVan = (soort) => assets.filter((a) => a.soort === soort);
  // De gekozen asset van deze soort, anders de eerste; null als er nog geen is.
  const gekozen = () => (voorAsset() ? assetsVan(doel.soort).find((a) => a.nummer === doel[doel.soort]) || assetsVan(doel.soort)[0] || null : null);
  function huidigeUrl() {
    if (eigenLink()) return doel.eigen;
    if (!voorAsset()) return `${APP_URL}?${new URLSearchParams({ key: qrkey })}`;
    const a = gekozen();
    return a && `${APP_URL}?${new URLSearchParams({ asset: a.nummer, [a.soort === "machine" ? "machine" : "positie"]: a.naam })}`;
  }
  function volgendNummer(soort) {
    const voor = soort === "machine" ? "M-" : "L-";
    const hoogste = Math.max(0, ...assets.map((a) => (a.nummer.startsWith(voor) ? Number(a.nummer.slice(2)) || 0 : 0)));
    return voor + String(hoogste + 1).padStart(4, "0");
  }

  function tekenAssets() {
    $("assetbeheer").hidden = !voorAsset();
    if (!voorAsset()) return;
    const machine = doel.soort === "machine", nu = gekozen();
    $("assetlijst").innerHTML = assetsVan(doel.soort).map((a) =>
      `<button type="button" data-asset="${esc(a.nummer)}" aria-pressed="${a === nu}"><b>${esc(a.nummer)}</b> ${esc(a.naam)}</button>`).join("");
    $("assetweg").hidden = !nu;
    if (nu) $("assetweg").textContent = `Verwijder ${nu.nummer}`;
    $("assetnaamlabel").textContent = soortnaam(doel.soort);
    $("assetnaam").placeholder = machine ? "Klimaatcomputer kap 2" : "KAP2-RIJ14-VAK3";
    $("assetnummer").value = volgendNummer(doel.soort);
    $("assetnaam").value = "";
    $("assetfout").hidden = true;
  }

  function tekenQr() {
    const url = huidigeUrl(), a = gekozen(), machine = doel.soort === "machine";
    $("postertitel").textContent = machine ? "Scan en maak een machinenotitie" : "Scan en maak een plantnotitie";
    $("posteruitleg").textContent = `Richt je telefooncamera op de code. Je komt direct in het formulier${voorAsset() ? ` van deze ${doel.soort}` : ""}: foto, ${voorAsset() ? "" : "plant, "}aantekening, klaar.`;
    $("posterdossier").textContent = machine ? "Naar het machinedossier" : "Naar het plantdossier";
    $("keyuitleg").textContent = !voorAsset() ? "Deze code is voor één persoon. Maak voor de volgende persoon een nieuwe key."
      : a ? `Deze code hoort bij één ${doel.soort}. Iedereen mag hem scannen.`
      : `Nog geen ${doel.soort} toegevoegd. Vul hieronder een assetnummer in, dan verschijnt hier de code.`;
    $("keyuitleg").hidden = eigenLink();
    $("nieuwekey").hidden = eigenLink() || voorAsset();
    $("qrasset").hidden = !a;
    if (a) $("qrasset").innerHTML = `<span>${soortnaam(a.soort)} ${esc(a.nummer)}</span><strong>${esc(a.naam)}</strong>`;
    $("qrcode").hidden = $("qrurl").hidden = $("kopieer").hidden = !url;
    document.querySelectorAll("[data-doel]").forEach((k) => k.setAttribute("aria-pressed", String(k.dataset.doel === doel.soort)));
    $("doel-eigen").hidden = doel.soort !== "eigen";
    if (!url) return;
    const q = qrcode(0, "M");
    q.addData(url);
    q.make();
    const n = q.getModuleCount(), rand = 4;
    let d = "";
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (q.isDark(r, c)) d += `M${c + rand} ${r + rand}h1v1h-1z`;
    $("qrcode").innerHTML = `<svg viewBox="0 0 ${n + 2 * rand} ${n + 2 * rand}" shape-rendering="crispEdges" role="img" aria-label="QR-code naar ${esc(url)}"><rect width="100%" height="100%" fill="#fff"/><path d="${d}" fill="#0b2416"/></svg>`;
    $("qrurl").textContent = url.replace(/^https?:\/\//, "");
  }
  $("doel-eigen").value = doel.eigen || "";
  document.querySelectorAll("[data-doel]").forEach((k) => k.addEventListener("click", () => {
    doel.soort = k.dataset.doel;
    bewaarAssets();
    if (doel.soort === "eigen") $("doel-eigen").focus();
  }));
  function bewaarAssets() { schrijf(SLEUTEL.assets, assets); schrijf(SLEUTEL.doel, doel); tekenAssets(); tekenQr(); }
  $("assetlijst").addEventListener("click", (e) => {
    const nummer = e.target.closest("[data-asset]")?.dataset.asset;
    if (nummer) { doel[doel.soort] = nummer; bewaarAssets(); }
  });
  $("assetform").addEventListener("submit", (e) => {
    e.preventDefault();
    const soort = doel.soort, nummer = $("assetnummer").value.trim().toUpperCase(), naam = nettePlek($("assetnaam").value.trim());
    const bestaand = assets.find((a) => a.nummer === nummer);
    const fout = !ASSETNUMMER.test(nummer) ? "Gebruik voor het assetnummer alleen letters, cijfers, punten en streepjes."
      : !naam ? (soort === "machine" ? "Vul de naam van de machine in." : "Vul de locatie in.")
      : bestaand && bestaand.soort !== soort ? `${nummer} is al in gebruik voor een ${bestaand.soort}.` : "";
    if (fout) { $("assetfout").textContent = fout; $("assetfout").hidden = false; return; }
    if (bestaand) bestaand.naam = naam; else assets.push({ nummer, soort, naam });
    doel[soort] = nummer;
    bewaarAssets();
    $("qrasset").scrollIntoView({ block: "center" });
    toast(bestaand ? `${nummer} gewijzigd. Druk de code opnieuw af.` : `${nummer} toegevoegd`);
  });
  $("assetweg").addEventListener("click", () => {
    const weg = gekozen(), plek = assets.indexOf(weg);
    assets.splice(plek, 1);
    bewaarAssets();
    toast(`${weg.nummer} verwijderd`, "Ongedaan maken", () => { assets.splice(plek, 0, weg); doel[weg.soort] = weg.nummer; bewaarAssets(); });
  });
  $("doel-eigen").addEventListener("input", (e) => { doel.eigen = e.target.value.trim(); schrijf(SLEUTEL.doel, doel); tekenQr(); });
  $("nieuwekey").addEventListener("click", () => {
    const vorige = qrkey;
    qrkey = nieuweKey();
    schrijf(SLEUTEL.qrkey, qrkey);
    tekenQr();
    toast("Nieuwe key gemaakt", "Ongedaan maken", () => { qrkey = vorige; schrijf(SLEUTEL.qrkey, qrkey); tekenQr(); });
  });
  $("kopieer").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(huidigeUrl()); toast("Link gekopieerd"); }
    catch { toast("Kopiëren lukt hier niet; selecteer de link onder de code."); }
  });

  /* ---------- Schermen (hash: #formulier of #qr) ---------- */
  function route() {
    const naam = location.hash === "#qr" ? "qr" : "formulier";
    $("scherm-formulier").hidden = naam !== "formulier";
    $("scherm-qr").hidden = naam !== "qr";
    document.querySelectorAll("[data-route]").forEach((a) => { if (a.dataset.route === naam) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    if (naam === "qr") { tekenAssets(); tekenQr(); }
  }
  addEventListener("hashchange", route);

  tekenWie();
  tekenLijst();
  tekenPlantlijst();
  route();
}
