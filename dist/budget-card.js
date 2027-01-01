// Carte Budget : affiche le capteur créé par l'application « Budget ».
const MONTHS = ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"];

// Charte : fond, carte, texte, texte doux, trait, positif, alerte, accent
const THEMES = {"ocean":{"light":["#f2f7fb","#ffffff","#142433","#5b7183","#dbe7f0","#0f7a55","#b8470f","#0369a1","#ffffff"],"dark":["#0f1720","#182431","#eef6fb","#93a8bb","#27384a","#34d399","#fb923c","#38bdf8","#06202e"]},"foret":{"light":["#f2f8f4","#ffffff","#14261f","#5a7269","#dae9e0","#3f6f0f","#a45a06","#047857","#ffffff"],"dark":["#0f1714","#18231f","#eef5f1","#93a89d","#283a32","#a3e635","#fbbf24","#10b981","#04231a"]},"braise":{"light":["#fbf6f2","#ffffff","#2b1c14","#7d685d","#eee0d6","#4d7c0f","#b91c1c","#c2410c","#ffffff"],"dark":["#17110f","#251b17","#faf1ec","#b29f95","#3d2d26","#a3e635","#f87171","#f97316","#2a1204"]}};

class BudgetCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        { name: "titre", selector: { text: {} } },
        { name: "annee", selector: { select: { mode: "dropdown", custom_value: true, options: [
          { value: "courante", label: "Année en cours" },
          ...[2026, 2027, 2028, 2029, 2030].map((a) => ({ value: String(a), label: String(a) })) ] } } },
        { name: "mois", selector: { select: { mode: "dropdown", options: [
          { value: "courant", label: "Mois en cours" },
          ...MONTHS.map((m, i) => ({ value: String(i + 1), label: m })) ] } } },
        { name: "entite", selector: { entity: { domain: "sensor" } } },
        { name: "theme", selector: { select: { mode: "dropdown", options: [
          { value: "appli", label: "Comme l'appli" }, { value: "ocean", label: "Océan" },
          { value: "foret", label: "Forêt" }, { value: "braise", label: "Braise" },
          { value: "ha", label: "Thème Home Assistant" } ] } } },
      ],
      computeLabel: (s) => ({ titre: "Titre", annee: "Année", mois: "Mois", entite: "Capteur", theme: "Couleurs" })[s.name],
    };
  }
  static getStubConfig() { return { titre: "Budget", annee: "courante", mois: "courant", entite: "sensor.budget_reste", theme: "appli" }; }

  setConfig(config) {
    this.config = config;
    this.shift = 0;
    this.key = null;
    this.render();
  }

  set hass(hass) {
    this._hass = hass;
    const state = hass.states[this.config.entite || "sensor.budget_reste"];
    const key = state ? state.last_updated : "none";
    if (key !== this.key) { this.key = key; this.state = state; this.render(); }
  }

  getCardSize() { return 6; }

  month() {
    const now = new Date();
    const year = Number(this.config.annee) || now.getFullYear();
    const m = !this.config.mois || this.config.mois === "courant" ? now.getMonth() : Number(this.config.mois) - 1;
    const d = new Date(year, m + this.shift, 1);
    return [d.getFullYear(), d.getMonth()];
  }

  // Clair ou sombre : d'après la couleur du texte du tableau de bord, même avec un thème maison.
  dark() {
    const probe = document.createElement("i");
    probe.style.color = "var(--primary-text-color)";
    this.shadowRoot.appendChild(probe);
    const rgb = getComputedStyle(probe).color.match(/\d+/g);
    probe.remove();
    if (rgb && this.isConnected) return 0.3 * rgb[0] + 0.6 * rgb[1] + 0.1 * rgb[2] > 140;
    return !!this._hass?.themes?.darkMode;
  }

  colors() {
    let name = this.config.theme || "appli";
    if (name === "appli") name = this.state?.attributes.theme || "ocean";
    const theme = THEMES[name];
    if (!theme) return "";
    const [, card, ink, soft, line, ok, bad, accent] = theme[this.dark() ? "dark" : "light"];
    return `ha-card{background:${card};color:${ink};--primary-text-color:${ink};--secondary-text-color:${soft};--divider-color:${line};--success-color:${ok};--warning-color:${bad};--primary-color:${accent}}`;
  }

  connectedCallback() { this.render(); }

  render() {
    if (!this.config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (e) => {
        const b = e.target.closest("button");
        if (b && "more" in b.dataset) { this.open = !this.open; this.render(); }
        else if (b) { this.shift = b.dataset.step === "0" ? 0 : this.shift + Number(b.dataset.step); this.render(); }
      });
    }
    const esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
    const eur = (v) => Math.round(v).toLocaleString("fr-BE") + " €";
    const [y, m] = this.month();
    const id = (yy) => `${yy}-${String(m + 1).padStart(2, "0")}`;
    const hist = (this.state && this.state.attributes.historique) || {};
    const data = hist[id(y)], before = hist[id(y - 1)];
    let body = `<p class="none">Pas encore de données pour ce mois.</p>`;
    if (data) {
      const rest = data.e - data.s;
      const cats = Object.entries(data.c);
      const max = Math.max(1, ...cats.map((c) => c[1]));
      // On ne compare que des mois terminés : un mois en cours paraîtrait toujours meilleur.
      const now = new Date(), over = id(y) < `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
      const diff = before && over ? before.s - data.s : null;
      body = `<div class="rest ${rest >= 0 ? "ok" : "bad"}">${rest >= 0 ? "🙂" : "⚠️"} ${eur(Math.abs(rest))}</div>
        <div class="sub">${rest >= 0 ? "restant" : "de dépassement"}</div>
        <div class="two"><span>Rentré <b>${eur(data.e)}</b></span><span>Dépensé <b>${eur(data.s)}</b></span></div>
        ${diff === null ? "" : `<div class="sub ${diff >= 0 ? "ok" : "bad"}">${eur(Math.abs(diff))} de ${diff >= 0 ? "moins" : "plus"} dépensé qu'en ${MONTHS[m]} ${y - 1}</div>`}
        ${cats.map(([n, v]) => {
          const bar = `<div class="bar" style="width:${Math.max(2, (v / max) * 100)}%"></div>`;
          if (n !== "Le reste" || !data.r) return `<div class="row"><span>${esc(n)}</span><b>${eur(v)}</b></div>${bar}`;
          const detail = this.open ? `<div class="detail">${Object.entries(data.r).map(([dn, dv]) => `<div class="row"><span>${esc(dn)}</span><b>${eur(dv)}</b></div>`).join("")}</div>` : "";
          return `<button class="row more" data-more aria-expanded="${!!this.open}"><span>${esc(n)} ${this.open ? "▾" : "▸"}</span><b>${eur(v)}</b></button>${bar}${detail}`;
        }).join("")}`;
    }
    this.shadowRoot.innerHTML = `<style>
      ha-card{padding:16px} .head{display:flex;align-items:center;justify-content:space-between;text-transform:capitalize;font-size:1.15em}
      button{font:inherit;color:inherit;background:none;border:1px solid var(--divider-color);border-radius:50%;width:40px;height:40px;cursor:pointer}
      .head .title{border:0;width:auto;border-radius:8px;text-transform:capitalize;font-weight:600}
      .rest{font-size:2.6em;font-weight:800;text-align:center;margin-top:12px}.sub,.none{text-align:center;color:var(--secondary-text-color);margin:4px 0}
      .ok{color:var(--success-color,#1a7f4b)}.bad{color:var(--warning-color,#c2410c)}
      .two{display:flex;justify-content:space-around;margin:10px 0}
      .row{display:flex;justify-content:space-between;margin-top:10px}.bar{height:6px;border-radius:6px;background:var(--primary-color)}
      button.more{width:100%;height:auto;border:0;border-radius:0;padding:0;min-height:28px;align-items:center}
      .detail{margin:4px 0 0 12px;font-size:.92em;color:var(--secondary-text-color)}.detail .row{margin-top:6px}
      ${this.colors()}
    </style>
    <ha-card>${this.config.titre ? `<h3>${esc(this.config.titre)}</h3>` : ""}
      <div class="head"><button data-step="-1" aria-label="Mois précédent">‹</button>
      <button class="title" data-step="0">${MONTHS[m]} ${y}</button>
      <button data-step="1" aria-label="Mois suivant">›</button></div>${body}</ha-card>`;
  }
}
customElements.define("budget-card", BudgetCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "budget-card", name: "Budget", description: "Reste du mois et dépenses" });
