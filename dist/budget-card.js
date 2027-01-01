// Carte Budget : affiche le capteur créé par l'application « Budget ».
const MONTHS = ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"];

// Charte : fond, carte, texte, texte doux, trait, positif, alerte, accent
const THEMES = {"ocean":{"light":["#f2f7fb","#ffffff","#142433","#5b7183","#dbe7f0","#0f7a55","#b8470f","#0369a1","#ffffff"],"dark":["#0f1720","#182431","#eef6fb","#93a8bb","#27384a","#34d399","#fb923c","#38bdf8","#06202e"]},"foret":{"light":["#f2f8f4","#ffffff","#14261f","#5a7269","#dae9e0","#3f6f0f","#a45a06","#047857","#ffffff"],"dark":["#0f1714","#18231f","#eef5f1","#93a89d","#283a32","#a3e635","#fbbf24","#10b981","#04231a"]},"braise":{"light":["#fbf6f2","#ffffff","#2b1c14","#7d685d","#eee0d6","#4d7c0f","#b91c1c","#c2410c","#ffffff"],"dark":["#17110f","#251b17","#faf1ec","#b29f95","#3d2d26","#a3e635","#f87171","#f97316","#2a1204"]}};

// Le mois choisi est commun aux cartes réglées pareil (même capteur, année et mois).
const SHIFTS = {}, CARDS = new Set();

class BudgetCard extends HTMLElement {
  get group() { return `${this.config.entite || "sensor.budget_reste"}|${this.config.annee || "courante"}|${this.config.mois || "courant"}`; }
  get shift() { return SHIFTS[this.group] || 0; }
  set shift(v) {
    SHIFTS[this.group] = v;
    CARDS.forEach((c) => { if (c !== this && c.group === this.group) c.render(); });
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "titre", selector: { text: {} } },
        { name: "vue", selector: { select: { mode: "dropdown", options: [
          { value: "mois", label: "Reste du mois" }, { value: "budgets", label: "Budgets à tenir" }, { value: "repas", label: "Titres-repas" } ] } } },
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
      computeLabel: (s) => ({ titre: "Titre", vue: "Affichage", annee: "Année", mois: "Mois", entite: "Capteur", theme: "Couleurs" })[s.name],
    };
  }
  static getStubConfig() { return { titre: "Budget", annee: "courante", mois: "courant", entite: "sensor.budget_reste", theme: "appli" }; }

  setConfig(config) {
    this.config = config;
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
    let now = new Date();
    // Après la paie, le mois du budget est déjà le suivant.
    const next = new Date(now.getFullYear(), now.getMonth() + 1, 1);
    const key = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}`;
    const auto = !Number(this.config.annee) && (!this.config.mois || this.config.mois === "courant");
    if (auto && this.state?.attributes.historique?.[key]) now = next;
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

  connectedCallback() { CARDS.add(this); this.render(); }
  disconnectedCallback() { CARDS.delete(this); }

  render() {
    if (!this.config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (e) => {
        const b = e.target.closest("button");
        if (b) { this.shift = b.dataset.step === "0" ? 0 : this.shift + Number(b.dataset.step); this.render(); }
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
        ${cats.map(([n, v]) => `<div class="row"><span>${esc(n)}</span><b>${eur(v)}</b></div><div class="bar" style="width:${Math.max(2, (v / max) * 100)}%"></div>`).join("")}`;
    }
    // Les titres-repas s'ajoutent au budget Nourriture : le dépensé, et le solde restant pour le mois en cours.
    const repas = this.state?.attributes.repas, mine = (b) => /nourriture/i.test(b.nom);
    const meal = repas?.mois[id(y)] || 0, start = repas?.dispo?.[id(y)];
    const left = repas && repas.courant === id(y) && start !== undefined ? start - meal : 0;
    const gauge = (name, spent, total, note) => {
      const over = spent > total;
      return `<div class="row"><span>${esc(name)}</span><b class="${over ? "bad" : "ok"}">${over ? eur(spent - total) + " de trop" : "reste " + eur(total - spent)}</b></div>
        <div class="bar" style="width:${total ? Math.max(2, Math.min(100, (spent / total) * 100)) : 2}%;background:var(--${over ? "warning" : "success"}-color)"></div>
        <div class="of">${eur(spent)} sur ${eur(total)}${note || ""}</div>`;
    };
    const bank = (b) => b.cats.reduce((a, n) => a + ((data && data.c[n]) || 0), 0);
    if (this.config.vue === "budgets") {
      const list = this.state?.attributes.budgets || [];
      body = list.length ? list.map((b) => {
        const extra = mine(b) ? meal + left : 0;
        return gauge(b.nom, bank(b) + (mine(b) ? meal : 0), b.montant + extra, extra ? ", titres-repas compris" : "");
      }).join("") : `<p class="none">Fixe tes budgets dans l'appli, page Épargner.</p>`;
    }
    if (this.config.vue === "repas") {
      const cents = (v) => v.toLocaleString("fr-BE", { style: "currency", currency: "EUR" });
      if (!repas) body = `<p class="none">Connecte Pluxee dans l'appli, Réglages puis Comptes.</p>`;
      else if (start === undefined) body = `<p class="none">Pas de titres-repas pour ce mois.</p>`;
      else {
        const rest = start - meal;
        // Titres déjà arrivés pour le mois suivant (avant le jour de la paie).
        const later = repas.courant === id(y) ? repas.solde - rest : 0;
        body = `<div class="rest ${rest >= 0 ? "ok" : "bad"}">${cents(rest)}</div><div class="sub">restant</div>
          <div class="two"><span>Au début <b>${cents(start)}</b></span><span>Dépensé <b>${cents(meal)}</b></span></div>
          <div class="track"><div class="bar" style="width:${start ? Math.max(2, Math.min(100, (meal / start) * 100)) : 2}%;background:var(--success-color)"></div></div>
          ${later > 0.005 ? `<div class="sub">${cents(later)} déjà arrivés pour le mois suivant</div>` : ""}`;
      }
    }
    const alerts = (this.state && this.state.attributes.alertes) || [];
    if (alerts.length && (this.config.vue || "mois") === "mois") body = `<div class="alerts">${alerts.map((a) => `<div>${esc(a.texte)}</div>`).join("")}</div>` + body;
    this.shadowRoot.innerHTML = `<style>
      ha-card{padding:16px} .head{display:flex;align-items:center;justify-content:space-between;text-transform:capitalize;font-size:1.15em}
      button{font:inherit;color:inherit;background:none;border:1px solid var(--divider-color);border-radius:50%;width:40px;height:40px;cursor:pointer}
      .head .title{border:0;width:auto;border-radius:8px;text-transform:capitalize;font-weight:600}
      .rest{font-size:2.6em;font-weight:800;text-align:center;margin-top:12px}.sub,.none{text-align:center;color:var(--secondary-text-color);margin:4px 0}
      .ok{color:var(--success-color,#1a7f4b)}.bad{color:var(--warning-color,#c2410c)}
      .two{display:flex;justify-content:space-around;margin:10px 0}
      .alerts{border:1px solid var(--warning-color,#c2410c);border-radius:12px;padding:8px 12px;margin-top:12px}.alerts div{margin:4px 0}
      .of{color:var(--secondary-text-color);font-size:.9em}.row{display:flex;justify-content:space-between;margin-top:10px}.bar{height:6px;border-radius:6px;background:var(--primary-color)}
      .track{background:var(--divider-color);border-radius:6px;margin-top:8px}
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
