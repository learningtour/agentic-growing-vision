/* KasScan plantnotitie: formulier (foto + aantekening) en QR-scherm.
   Geen inline scripts of stijlen, zodat de pagina ook onder een strikte CSP draait
   (script-src 'self'; style-src 'self'; img-src 'self' data:). */
{
  const APP_URL = "https://app.agenticlearning.eu/agenticgrowing/qr";
  const DEMO_URL = "https://claude.ai/artifact/JXX6yy7HeoVgNU2c4ZRSQL"; // deze mockup als artifact
  const SLEUTEL = { toestel: "kasscan.toestel", notities: "kasscan.notities", doel: "kasscan.qrdoel" };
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

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const lees = (k, standaard) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : standaard; } catch { return standaard; } };
  const schrijf = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } };
  const nieuwId = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2)).replace(/-/g, "").slice(0, 12);
  const tijd = (iso) => new Date(iso).toLocaleString("nl-NL", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const datum = (iso) => new Date(iso).toLocaleDateString("nl-NL", { day: "numeric", month: "long", year: "numeric" });

  let toestel = lees(SLEUTEL.toestel, null);
  let notities = lees(SLEUTEL.notities, []);
  let foto = null; // { volledig: dataURL, duim: dataURL }
  let wisselNaam = false;

  /* ---------- Herkenning van dit toestel ---------- */
  function tekenWie() {
    const bekend = toestel && toestel.naam && !wisselNaam;
    const aantal = notities.filter((n) => n.toestel === toestel?.id).length;
    $("wie").innerHTML = bekend
      ? `<div class="welkom"><div><strong>Welkom terug, ${esc(toestel.naam)}</strong><div class="meta"><span class="toestel">Dit toestel is herkend</span> · ${aantal} ${aantal === 1 ? "notitie" : "notities"} · sinds ${esc(datum(toestel.sinds))}</div></div>
         <button type="button" class="knop stil" id="nietik">Niet ${esc(toestel.naam)}?</button></div>`
      : `<label>Je naam
           <input type="text" id="naam" name="naam" autocomplete="name" placeholder="Voornaam" value="">
         </label>
         <p class="uitleg">De app onthoudt je naam op dit toestel. Scan je later opnieuw, dan word je herkend.</p>`;
    $("nietik")?.addEventListener("click", () => { wisselNaam = true; tekenWie(); $("naam").focus(); });
  }

  /* ---------- Formulier ---------- */
  $("chips").innerHTML = KENMERKEN.map(([id, tekst, zorg]) =>
    `<label><input type="checkbox" id="tag-${id}" name="kenmerk" value="${id}"${zorg ? ' class="zorg"' : ""}><span>${tekst}</span></label>`).join("");

  function tekenPlantlijst() {
    const namen = [...new Set(notities.map((n) => n.plant).filter(Boolean))].slice(0, 20);
    $("plantlijst").innerHTML = namen.map((n) => `<option value="${esc(n)}"></option>`).join("");
  }

  const params = new URLSearchParams(location.search);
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
    const naam = naamVeld ? naamVeld.value.trim() : toestel.naam;
    const plant = $("plant").value.trim();
    const positie = $("positie").value.trim().toUpperCase();
    const kenmerken = [...document.querySelectorAll('input[name=kenmerk]:checked')].map((i) => i.value);
    const tekst = $("notitie").value.trim();

    if (naamVeld && !naam) { toonFout("Vul je naam in, dan weet het dossier van wie de notitie is."); naamVeld.focus(); return; }
    if (!foto) { toonFout("Maak of kies eerst een foto van de plant."); $("foto").focus(); return; }
    if (!plant) { toonFout("Welke plant is het? Vul een naam of nummer in."); $("plant").focus(); return; }
    if (!kenmerken.length && !tekst) { toonFout("Tik aan wat je ziet of schrijf een korte aantekening."); $("notitie").focus(); return; }

    if (!toestel) toestel = { id: nieuwId(), naam, sinds: new Date().toISOString() };
    toestel.naam = naam;
    wisselNaam = false;
    schrijf(SLEUTEL.toestel, toestel);

    const notitie = { id: nieuwId(), tijd: new Date().toISOString(), toestel: toestel.id, door: naam, plant, positie, kenmerken, tekst, duim: foto.duim };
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
      <p><strong>${esc(plant)}</strong>${positie ? " · " + esc(positie) : ""}<br>Notitie van ${esc(naam)}, ${esc(tijd(notitie.tijd))}</p>
      ${pillen(kenmerken)}${tekst ? `<p>${esc(tekst)}</p>` : ""}
      <button type="button" class="knop" id="volgende">Volgende plant</button>`;
    $("volgende").addEventListener("click", () => {
      $("bevestiging").hidden = true;
      $("notitieform").hidden = false;
      tekenWie();
      $("plant").focus();
    });
    tekenWie();
    tekenLijst();
    tekenPlantlijst();
    $("bevestiging").scrollIntoView({ block: "start" });
  });

  /* ---------- Lijst van notities op dit toestel ---------- */
  const labelVan = Object.fromEntries(KENMERKEN.map(([id, tekst, zorg]) => [id, { tekst, zorg }]));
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
        ${n.duim ? `<img src="${n.duim}" alt="Foto van ${esc(n.plant)}">` : `<img alt="">`}
        <div>
          <h3>${esc(n.plant)}</h3>
          <div class="meta">${esc(tijd(n.tijd))}${n.positie ? " · " + esc(n.positie) : ""} · ${esc(n.door)}</div>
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
  let doel = lees(SLEUTEL.doel, { soort: "app", eigen: DEMO_URL });
  const geldig = (u) => /^https?:\/\/\S+$/i.test(u);
  function huidigeUrl() { return doel.soort === "eigen" && geldig(doel.eigen) ? doel.eigen : APP_URL; }

  function tekenQr() {
    const url = huidigeUrl();
    const q = qrcode(0, "M");
    q.addData(url);
    q.make();
    const n = q.getModuleCount(), rand = 4;
    let d = "";
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (q.isDark(r, c)) d += `M${c + rand} ${r + rand}h1v1h-1z`;
    $("qrcode").innerHTML = `<svg viewBox="0 0 ${n + 2 * rand} ${n + 2 * rand}" shape-rendering="crispEdges" role="img" aria-label="QR-code naar ${esc(url)}"><rect width="100%" height="100%" fill="#fff"/><path d="${d}" fill="#0b2416"/></svg>`;
    $("qrurl").textContent = url.replace(/^https?:\/\//, "");
    $("doel-app").setAttribute("aria-pressed", String(doel.soort !== "eigen"));
    $("doel-eigen-knop").setAttribute("aria-pressed", String(doel.soort === "eigen"));
    $("doel-eigen").hidden = doel.soort !== "eigen";
  }
  $("doel-eigen").value = doel.eigen || DEMO_URL;
  $("doel-app").addEventListener("click", () => { doel.soort = "app"; schrijf(SLEUTEL.doel, doel); tekenQr(); });
  $("doel-eigen-knop").addEventListener("click", () => { doel.soort = "eigen"; schrijf(SLEUTEL.doel, doel); tekenQr(); $("doel-eigen").focus(); });
  $("doel-eigen").addEventListener("input", (e) => { doel.eigen = e.target.value.trim(); schrijf(SLEUTEL.doel, doel); tekenQr(); });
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
    if (naam === "qr") tekenQr();
  }
  addEventListener("hashchange", route);

  tekenWie();
  tekenLijst();
  tekenPlantlijst();
  route();
}
