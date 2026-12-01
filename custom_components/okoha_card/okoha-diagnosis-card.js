/**
 * Diagnostics & Predictive Warnings (FR)
 * type: custom:okoha-diagnosis-card
 *
 * Reads sensor.okoha_diagnostic* attributes and calls okoha.maintenance_done
 */
class OkohaDiagnosisCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) this._build();
    this._refresh();
  }

  getCardSize() {
    return 5;
  }

  _findDiagnosisId() {
    if (this._config.entity) return this._config.entity;
    const ids = Object.keys(this._hass?.states || {}).filter(
      (id) => id.startsWith("sensor.") && id.includes("okoha") && id.includes("diagnos")
    );
    return ids[0] || null;
  }

  _build() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const title = this._config.title || "Diagnostic chaudière";
    this.shadowRoot.innerHTML = `
      <ha-card header="${title}">
        <style>
          .wrap { padding: 4px 16px 16px; display: grid; gap: 12px; }
          .badge {
            display: inline-flex; align-items: center; gap: 8px;
            padding: 8px 12px; border-radius: 10px; font-weight: 650;
            width: fit-content;
          }
          .badge .dot {
            width: 10px; height: 10px; border-radius: 50%;
            background: currentColor;
          }
          .ok { background: color-mix(in srgb, var(--success-color, #2e7d32) 18%, transparent); color: var(--success-color, #2e7d32); }
          .notice { background: color-mix(in srgb, #f9a825 18%, transparent); color: #f9a825; }
          .inefficient { background: color-mix(in srgb, #fb8c00 18%, transparent); color: #fb8c00; }
          .maintenance_due, .warning { background: color-mix(in srgb, #ef6c00 18%, transparent); color: #ef6c00; }
          .fault { background: color-mix(in srgb, var(--error-color, #c62828) 18%, transparent); color: var(--error-color, #c62828); }
          .summary { font-size: 0.95rem; line-height: 1.35; }
          .metrics { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; }
          .tile {
            background: var(--secondary-background-color);
            border-radius: 8px; padding: 8px 10px;
          }
          .tile .l { font-size: 0.7rem; opacity: 0.7; }
          .tile .v { font-weight: 600; margin-top: 2px; }
          .findings { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
          .findings li {
            background: var(--secondary-background-color);
            border-radius: 8px; padding: 8px 10px; font-size: 0.85rem;
          }
          .findings .code { font-size: 0.7rem; opacity: 0.65; margin-bottom: 2px; }
          .actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
          button {
            border: none; border-radius: 8px; padding: 10px 14px;
            background: var(--primary-color); color: var(--text-primary-color, #fff);
            font: inherit; cursor: pointer;
          }
          button.secondary {
            background: var(--secondary-background-color);
            color: var(--primary-text-color);
            border: 1px solid var(--divider-color);
          }
          button:disabled { opacity: 0.5; cursor: default; }
          .msg { font-size: 0.85rem; min-height: 1.2em; }
          .msg.ok { color: var(--success-color, #2e7d32); }
          .msg.err { color: var(--error-color, #c62828); }
          .empty { opacity: 0.65; font-size: 0.9rem; }
        </style>
        <div class="wrap">
          <div id="badge" class="badge ok"><span class="dot"></span><span id="status">—</span></div>
          <div id="summary" class="summary">Chargement…</div>
          <div class="metrics">
            <div class="tile"><div class="l">Démarrages / j</div><div class="v" id="starts">—</div></div>
            <div class="tile"><div class="l">Min / cycle</div><div class="v" id="runtime">—</div></div>
            <div class="tile"><div class="l">H depuis entretien</div><div class="v" id="maint">—</div></div>
          </div>
          <ul id="findings" class="findings"></ul>
          <div class="actions">
            <button id="maint_btn" type="button">Entretien effectué</button>
            <button id="refresh_btn" class="secondary" type="button">Actualiser</button>
            <span id="msg" class="msg"></span>
          </div>
        </div>
      </ha-card>
    `;
    this._built = true;
    this.shadowRoot.getElementById("maint_btn").addEventListener("click", () => this._maintenanceDone());
    this.shadowRoot.getElementById("refresh_btn").addEventListener("click", () => this._refresh());
  }

  _fmt(v, unit = "") {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    const s = Number.isFinite(n) ? (Math.abs(n) >= 10 ? n.toFixed(0) : n.toFixed(1)) : String(v);
    return unit ? `${s} ${unit}` : s;
  }

  _refresh() {
    if (!this._hass || !this._built) return;
    const id = this._findDiagnosisId();
    const st = id ? this._hass.states[id] : null;
    const root = this.shadowRoot;
    const msg = root.getElementById("msg");
    if (!st) {
      root.getElementById("status").textContent = "Indisponible";
      root.getElementById("summary").textContent =
        "Capteur diagnostic introuvable (sensor.okoha_diagnostic).";
      root.getElementById("findings").innerHTML = "";
      return;
    }
    const attrs = st.attributes || {};
    const status = st.state || "ok";
    const label = attrs.status_label || status;
    const badge = root.getElementById("badge");
    badge.className = `badge ${status}`;
    root.getElementById("status").textContent = label;
    root.getElementById("summary").textContent = attrs.summary || "Aucun message";
    root.getElementById("starts").textContent = this._fmt(attrs.starts_per_day, "/j");
    root.getElementById("runtime").textContent = this._fmt(attrs.runtime_per_start_min, "min");
    root.getElementById("maint").textContent = this._fmt(attrs.hours_since_maintenance, "h");

    const findings = attrs.findings || [];
    const list = root.getElementById("findings");
    if (!findings.length) {
      list.innerHTML = `<li class="empty">Rien à signaler — fonctionnement nominal.</li>`;
    } else {
      list.innerHTML = findings
        .map(
          (f) => `<li>
            <div class="code">${f.code || ""} · ${f.status || ""}</div>
            <div>${f.message || ""}</div>
          </li>`
        )
        .join("");
    }
    if (msg && !msg.dataset.sticky) msg.textContent = "";
  }

  async _maintenanceDone() {
    const root = this.shadowRoot;
    const btn = root.getElementById("maint_btn");
    const msg = root.getElementById("msg");
    btn.disabled = true;
    msg.className = "msg";
    msg.dataset.sticky = "1";
    msg.textContent = "Enregistrement…";
    try {
      await this._hass.callService("okoha", "maintenance_done", {});
      msg.className = "msg ok";
      msg.textContent = "Entretien enregistré.";
      setTimeout(() => {
        delete msg.dataset.sticky;
        this._refresh();
      }, 1200);
    } catch (err) {
      msg.className = "msg err";
      msg.textContent = err?.message || "Échec du service";
      delete msg.dataset.sticky;
    } finally {
      btn.disabled = false;
    }
  }

  static getStubConfig() {
    return { title: "Diagnostic chaudière" };
  }
}

customElements.define("okoha-diagnosis-card", OkohaDiagnosisCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "okoha-diagnosis-card",
  name: "OkoHA Diagnostic",
  description: "Diagnostics & alertes prédictives Ökofen (FR)",
});
