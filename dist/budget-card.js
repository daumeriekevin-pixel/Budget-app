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
          { value: "foret", label: "Forêt" }, { value: "braise", label: "Braise" }, { value: "ambre", label: "Ambre" }, { value: "aurore", label: "Aurore" },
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

  // Salaire, épargne du mois et de l'année ; alerte si on reprend plus qu'on ne met.
  savings(y, m, data, cents, eur) {
    const hist = (this.state && this.state.attributes.historique) || {};
    const upto = `${y}-${String(m + 1).padStart(2, "0")}`;
    const year = Object.keys(hist).filter((k) => k.startsWith(y + "-") && k <= upto).reduce((a, k) => {
      const ep = hist[k].ep || [0, 0];
      return [a[0] + ep[0], a[1] + ep[1]];
    }, [0, 0]);
    if (!data || (!year[0] && !year[1])) return "";
    const ep = data.ep || [0, 0];
    const line = (n, v, style) => `<div style="display:flex;justify-content:space-between;gap:10px;margin:4px 0;${style || ""}"><span>${n}</span><b>${v}</b></div>`;
    return `<div style="border-top:1px solid #ffffff1f;margin-top:10px;padding-top:10px">
      ${data.sal ? line("Salaire", eur(data.sal)) : ""}
      ${line("🐷 Pris sur l'épargne", eur(ep[1]), "color:#ffc94d")}
      ${line("⬆️ Mis de côté", eur(ep[0]), "color:#6ee7a0")}
      ${line(y + " : mis " + eur(year[0]), "repris " + eur(year[1]), "opacity:.75;font-size:13px")}
      ${year[1] > year[0] ? `<div style="border:1px solid #ff7a6b;border-radius:16px;padding:10px;margin-top:8px;font-size:13px">⚠️ Tu as repris ${eur(year[1] - year[0])} de plus que mis</div>` : ""}
    </div>`;
  }

  // Style « Aurore » : grand montant fin, anneaux concentriques, puis la liste.
  aurora(x) {
    const { esc, eur, cents, m, y, data, budgets, repas, start, meal, later, alerts } = x;
    const vue = this.config.vue || "mois";
    const HUES = ["#b08cff", "#ff7fc4", "#4fa3ff", "#38e0d4", "#ffc94d"];
    const rings = (items, center, label, single) => {
      const arcs = items.slice(0, 5).map((a, i) => {
        const r = single ? 86 : 94 - i * 12.5, w = single ? 12 : 8.5, len = 2 * Math.PI * r, p = Math.max(0, Math.min(1, a.p || 0));
        const circle = `<circle cx="100" cy="100" r="${r}" fill="none" stroke-width="${w}"`;
        return `${circle} stroke="#2b2740"/>` + (p ? `${circle} class="arc" stroke="${a.c}" stroke-linecap="round" stroke-dasharray="${(p * len).toFixed(1)} ${len.toFixed(1)}" transform="rotate(-90 100 100)"/>` : "");
      }).join("");
      return `<div class="rings"><svg viewBox="0 0 200 200" aria-hidden="true">${arcs}</svg><div><b class="${single ? "xl" : ""}">${center}</b><small>${label}</small></div></div>`;
    };
    const row = (n, v, color, cls) => `<div class="line"><i class="${color ? "dot" : "dot hollow"}" ${color ? `style="background:${color}"` : ""}></i><span>${esc(n)}</span><b class="${cls || ""}">${v}</b></div>`;
    let value = "–", sub = "", warn = false, ring = "", rows = `<p class="none">Pas encore de données pour ce mois.</p>`;
    if (vue === "budgets") {
      if (!budgets.length) rows = `<p class="none">Fixe tes budgets dans l'appli, page Épargner.</p>`;
      else {
        const over = budgets.filter((b) => b.spent > b.total), color = (b, i) => (b.spent > b.total ? "#ff7a6b" : HUES[i] || "#6d6787");
        value = over.length ? `${over.length} dépassé${over.length > 1 ? "s" : ""}` : "Tout va bien";
        warn = over.length > 0;
        sub = warn ? over.map((b) => `${esc(b.nom)} : ${eur(b.spent - b.total)} de trop`).join("<br>") : "aucun budget dépassé";
        ring = rings(budgets.map((b, i) => ({ p: b.total ? b.spent / b.total : 0, c: color(b, i) })), warn ? over.length : "✓", warn ? `dépassé${over.length > 1 ? "s" : ""}` : "tout va bien");
        rows = budgets.map((b, i) => row(b.nom, b.spent > b.total ? eur(b.spent - b.total) + " de trop" : "reste " + eur(b.total - b.spent), color(b, i), b.spent > b.total ? "bad" : "")).join("");
      }
    } else if (vue === "repas") {
      if (!repas) rows = `<p class="none">Connecte Pluxee dans l'appli, Réglages puis Comptes.</p>`;
      else if (start === undefined) rows = `<p class="none">Pas de titres-repas pour ce mois.</p>`;
      else {
        value = cents(start - meal); sub = "restant";
        const pct = start ? meal / start : 0;
        ring = rings([{ p: pct, c: HUES[0] }], Math.round(pct * 100) + " %", "dépensé", true);
        rows = row("Au début", cents(start)) + row("Dépensé", cents(meal), HUES[0]) + row("Restant", cents(start - meal), "#2b2740")
          + (later > 0.005 ? `<div class="sub">${cents(later)} déjà arrivés pour le mois suivant</div>` : "");
      }
    } else if (data) {
      const rest = data.e - data.s, cats = Object.entries(data.c).sort((a, b) => b[1] - a[1]), total = cats.reduce((a, c) => a + c[1], 0);
      value = eur(Math.abs(rest)); warn = rest < 0; sub = warn ? "de dépassement" : "restant";
      if (total) ring = rings(cats.map(([, v], i) => ({ p: v / total, c: HUES[i] })), eur(data.s), "dépensés");
      rows = cats.map(([n, v], i) => row(n, eur(v), HUES[i])).join("");
    }
    if (vue === "mois" && alerts.length) rows = `<div class="alerts">${alerts.map((a) => `<div>${esc(a.texte)}</div>`).join("")}</div>` + rows;
    if (vue === "mois") rows += this.savings(y, m, data, cents, eur);
    const name = (this.config.titre || { mois: "Dépenses", budgets: "Budgets", repas: "Titres-repas" }[vue]).replace(/ du mois$/i, "");
    const date = MONTHS[m][0].toUpperCase() + MONTHS[m].slice(1) + (y === new Date().getFullYear() ? "" : " " + y);
    this.shadowRoot.innerHTML = `<style>
      ha-card{background:radial-gradient(320px 300px at 18% 0,rgba(106,75,255,.5),rgba(163,107,255,.16) 50%,transparent 72%),radial-gradient(260px 260px at 100% 100%,rgba(163,107,255,.22),transparent 70%),#0c0a14;color:#f6f4ff;border:1px solid #ffffff1f;border-radius:32px;overflow:hidden;padding:24px 22px;font-variant-numeric:tabular-nums}
      .head{display:flex;align-items:center;gap:8px}
      button{font:inherit;color:#f6f4ff;background:#ffffff12;border:1px solid #ffffff3d;border-radius:50%;width:44px;height:44px;padding:0;font-size:1.5em;line-height:1;cursor:pointer;flex-shrink:0}
      .head .title{flex:1;width:auto;min-width:0;background:none;border:0;border-radius:8px;text-align:left;font-size:1.05em;font-weight:400}.title b{font-weight:800}
      .rest{font-size:3.4em;font-weight:300;letter-spacing:-.03em;line-height:1.1;margin-top:14px}.sub{color:#d4cee8}.warn{color:#ff7a6b;font-weight:600}
      .rings{position:relative;width:220px;max-width:80%;margin:16px auto}.rings svg{display:block;width:100%}.rings div{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;line-height:1.15}.rings b{font-size:1.5em;font-weight:300}.rings b.xl{font-size:2.4em}.rings small{color:#d4cee8}
      .line{display:flex;align-items:center;gap:12px;min-height:44px;border-top:1px solid #ffffff1f}.line span{flex:1;min-width:0}.line b{white-space:nowrap;font-weight:600}
      .dot{width:12px;height:12px;border-radius:50%;background:#6d6787;flex-shrink:0;box-sizing:border-box}.dot.hollow{background:none;border:2px solid #6d6787}
      .bad{color:#ff7a6b}.none{color:#d4cee8}.alerts{border:1px solid #ff7a6b;border-radius:16px;padding:8px 12px;margin:4px 0 10px}.alerts div{margin:4px 0}
      .arc{animation:arc 1.1s cubic-bezier(.25,.8,.3,1)}@keyframes arc{from{stroke-dasharray:0 999}}@media(prefers-reduced-motion:reduce){.arc{animation:none}}
    </style>
    <ha-card><div class="head"><button class="title" data-step="0"><b>${esc(name)}</b> · ${date}</button><button data-step="-1" aria-label="Mois précédent">‹</button><button data-step="1" aria-label="Mois suivant">›</button></div>
      <div class="rest">${value}</div><div class="sub ${warn ? "warn" : ""}">${sub}</div>${ring}<div class="rows">${rows}</div></ha-card>`;
  }

  // Style « Ambre » : en-tête brun, montant en gras et jauges en forme de tube.
  amber(x) {
    const { esc, eur, cents, m, y, data, budgets, repas, start, meal, later, alerts } = x;
    const vue = this.config.vue || "mois";
    const tube = (p) => `<div class="tube"><i style="clip-path:inset(0 ${(100 - Math.max(0, Math.min(100, p))).toFixed(1)}% 0 0 round 99px)"></i></div>`;
    const row = (n, v, p, cls) => `<div class="line"><div class="row"><span>${esc(n)}</span><b class="${cls || ""}">${v}</b></div>${p === undefined ? "" : tube(p)}</div>`;
    let value = "–", sub = "", warn = false, rows = `<p class="none">Pas encore de données pour ce mois.</p>`;
    if (vue === "budgets") {
      const over = budgets.filter((b) => b.spent > b.total);
      value = over.length ? `${over.length} dépassé${over.length > 1 ? "s" : ""}` : "Tout va bien";
      warn = over.length > 0;
      sub = warn ? over.map((b) => `${esc(b.nom)} : ${eur(b.spent - b.total)} de trop`).join("<br>") : "aucun budget dépassé";
      rows = budgets.map((b) => b.spent > b.total ? row(b.nom, eur(b.spent - b.total) + " de trop", 100, "bad")
        : row(b.nom, "reste " + eur(b.total - b.spent), b.total ? (b.spent / b.total) * 100 : 0, "left")).join("");
      if (!budgets.length) { value = "–"; sub = ""; rows = `<p class="none">Fixe tes budgets dans l'appli, page Épargner.</p>`; }
    } else if (vue === "repas") {
      if (!repas) rows = `<p class="none">Connecte Pluxee dans l'appli, Réglages puis Comptes.</p>`;
      else if (start === undefined) rows = `<p class="none">Pas de titres-repas pour ce mois.</p>`;
      else {
        value = cents(start - meal); sub = "restant";
        rows = row("Au début", cents(start)) + row("Dépensé", cents(meal), start ? (meal / start) * 100 : 0)
          + (later > 0.005 ? `<div class="sub">${cents(later)} déjà arrivés pour le mois suivant</div>` : "");
      }
    } else if (data) {
      const rest = data.e - data.s, cats = Object.entries(data.c), max = Math.max(1, ...cats.map((c) => c[1]));
      value = eur(Math.abs(rest)); warn = rest < 0; sub = warn ? "de dépassement" : "restant";
      rows = cats.map(([n, v]) => row(n, eur(v), (v / max) * 86)).join("");
    }
    if (vue === "mois" && alerts.length) rows = `<div class="alerts">${alerts.map((a) => `<div>${esc(a.texte)}</div>`).join("")}</div>` + rows;
    const name = (this.config.titre || { mois: "Dépenses", budgets: "Budgets", repas: "Titres-repas" }[vue]).replace(/ du mois$/i, "");
    const date = MONTHS[m][0].toUpperCase() + MONTHS[m].slice(1) + (y === new Date().getFullYear() ? "" : " " + y);
    const icon = vue === "mois" ? `<path d="M8.5 14 14 9l5.500 5v5.500h-11z" fill="none" stroke="#e9ae8c" stroke-width="1.5" stroke-linejoin="round"/>` : `<circle cx="14" cy="14" r="4.500" fill="#e9ae8c"/>`;
    this.shadowRoot.innerHTML = `<style>
      ha-card{background:#171516;color:#f7f3f0;border:1px solid #2e2a29;border-radius:24px;overflow:hidden}
      .top{background:linear-gradient(135deg,#3a2720,#2a1d18);border-bottom:1px solid #6e4b3b;padding:14px 20px 18px}
      .head{display:flex;align-items:center;gap:4px}.head svg{flex-shrink:0;margin-right:6px}
      button{font:inherit;color:#e9ae8c;background:none;border:0;width:40px;height:44px;padding:0;font-size:1.5em;cursor:pointer;flex-shrink:0}
      .head .title{flex:1;width:auto;min-width:0;color:#f7f3f0;font-size:1.05em;text-align:left}.title b{font-weight:800}
      .rest{font-size:2.5em;line-height:1.2;font-weight:800;margin-top:4px}.sub{color:#b3a9a4;font-size:.9em}.warn{color:#ff7f73}
      .rows{padding:18px 20px 22px;display:flex;flex-direction:column;gap:16px}.row{display:flex;justify-content:space-between;gap:10px}.row b{white-space:nowrap}
      .left{color:#e9ae8c}.bad{color:#ff7f73}.none{color:#b3a9a4;margin:0}
      .alerts{border:1px solid #ff7f73;border-radius:14px;padding:8px 12px}.alerts div{margin:4px 0}
      .tube{position:relative;height:14px;margin-top:8px;border-radius:99px;background:linear-gradient(180deg,#a79f9b,#fbf8f6 30%,#eae4e0 58%,#9f9692);box-shadow:inset 0 2px 4px rgba(0,0,0,.35),0 3px 6px rgba(0,0,0,.4)}
      .tube i{position:absolute;inset:2px;background:linear-gradient(180deg,rgba(255,255,255,.2),rgba(255,255,255,.7) 25%,rgba(255,255,255,.05) 50%,rgba(40,20,10,.3)),linear-gradient(90deg,#5dbb94,#f0b063 50%,#e8645a);animation:fill 1.2s cubic-bezier(.25,.8,.3,1)}
      @keyframes fill{from{clip-path:inset(0 100% 0 0 round 99px)}}@media(prefers-reduced-motion:reduce){.tube i{animation:none}}
    </style>
    <ha-card><div class="top"><div class="head"><svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="12.500" fill="none" stroke="#e9ae8c" stroke-width="1.5"/>${icon}</svg>
      <button class="title" data-step="0"><b>${esc(name)}</b> · ${date}</button><button data-step="-1" aria-label="Mois précédent">‹</button><button data-step="1" aria-label="Mois suivant">›</button></div>
      <div class="rest">${value}</div><div class="sub ${warn ? "warn" : ""}">${sub}</div></div><div class="rows">${rows}</div></ha-card>`;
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
    const name = this.config.theme || "appli";
    const style = name === "appli" ? this.state?.attributes.theme : name;
    if (style === "ambre" || style === "aurore") {
      const budgets = (this.state?.attributes.budgets || []).map((b) => ({ nom: b.nom, spent: bank(b) + (mine(b) ? meal : 0), total: b.montant + (mine(b) ? meal + left : 0) }));
      const later = repas && start !== undefined && repas.courant === id(y) ? repas.solde - (start - meal) : 0;
      const cents = (v) => v.toLocaleString("fr-BE", { style: "currency", currency: "EUR" });
      return this[style === "ambre" ? "amber" : "aurora"]({ esc, eur, cents, m, y, data, budgets, repas, start, meal, later, alerts });
    }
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
