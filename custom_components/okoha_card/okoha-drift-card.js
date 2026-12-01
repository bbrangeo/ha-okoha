/**
 * Drift index history + River forecast chart (FR)
 * type: custom:okoha-drift-card
 *
 * Reads attributes from sensor.okoha_indice_de_derive (history[], forecast[])
 */
class OkohaDriftCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) this._build();
    this._refresh();
  }

  getCardSize() {
    return 6;
  }

  _findEntity() {
    if (this._config.entity) return this._config.entity;
    const ids = Object.keys(this._hass?.states || {});
    return (
      ids.find((id) => id.includes("okoha") && id.includes("indice") && id.includes("deriv")) ||
      ids.find((id) => id.includes("okoha") && id.includes("drift_index")) ||
      ids.find((id) => id.startsWith("sensor.") && id.includes("okoha") && id.includes("deriv")) ||
      null
    );
  }

  _build() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const title = this._config.title || "Dérive & prévision";
    this.shadowRoot.innerHTML = `
      <ha-card header="${title}">
        <style>
          .wrap { padding: 4px 16px 16px; display: grid; gap: 12px; }
          .badge {
            display: inline-flex; align-items: center; gap: 8px;
            padding: 8px 12px; border-radius: 10px; font-weight: 650;
            width: fit-content;
          }
          .badge .dot { width: 10px; height: 10px; border-radius: 50%; background: currentColor; }
          .learning { background: color-mix(in srgb, #90a4ae 18%, transparent); color: #78909c; }
          .ok { background: color-mix(in srgb, var(--success-color, #2e7d32) 18%, transparent); color: var(--success-color, #2e7d32); }
          .alert { background: color-mix(in srgb, #ef6c00 18%, transparent); color: #ef6c00; }
          .fault { background: color-mix(in srgb, var(--error-color, #c62828) 18%, transparent); color: var(--error-color, #c62828); }
          .summary { font-size: 0.92rem; line-height: 1.35; }
          .metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
          @media (max-width: 700px) { .metrics { grid-template-columns: 1fr 1fr; } }
          .tile { background: var(--secondary-background-color); border-radius: 8px; padding: 8px 10px; }
          .tile .l { font-size: 0.7rem; opacity: 0.7; }
          .tile .v { font-weight: 600; margin-top: 2px; }
          .chart-wrap {
            background: var(--secondary-background-color);
            border-radius: 10px; padding: 8px 4px 4px;
          }
          svg { width: 100%; height: auto; display: block; }
          .legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 0.75rem; opacity: 0.85; }
          .legend span { display: inline-flex; align-items: center; gap: 6px; }
          .swatch { width: 16px; height: 3px; border-radius: 2px; }
          .empty { opacity: 0.65; font-size: 0.9rem; padding: 8px 0; }
        </style>
        <div class="wrap">
          <div id="badge" class="badge learning"><span class="dot"></span><span id="status">—</span></div>
          <div id="summary" class="summary">Chargement…</div>
          <div class="metrics">
            <div class="tile"><div class="l">Indice</div><div class="v" id="index">—</div></div>
            <div class="tile"><div class="l">Anomalie</div><div class="v" id="anom">—</div></div>
            <div class="tile"><div class="l">Prévision 7 j</div><div class="v" id="f7">—</div></div>
            <div class="tile"><div class="l">Jours seuil</div><div class="v" id="days">—</div></div>
          </div>
          <div class="chart-wrap" id="chart"></div>
          <div class="legend">
            <span><i class="swatch" style="background:var(--primary-color)"></i> Historique</span>
            <span><i class="swatch" style="background:#fb8c00;border-top:2px dashed #fb8c00;height:0"></i> Prévision</span>
            <span><i class="swatch" style="background:#ef6c00"></i> Seuil 50</span>
            <span><i class="swatch" style="background:#c62828"></i> Seuil 70</span>
          </div>
        </div>
      </ha-card>
    `;
    this._built = true;
  }

  _fmt(v, digits = 0) {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    if (!Number.isFinite(n)) return String(v);
    return n.toFixed(digits);
  }

  _refresh() {
    if (!this._hass || !this._built) return;
    const id = this._findEntity();
    const st = id ? this._hass.states[id] : null;
    const root = this.shadowRoot;
    if (!st) {
      root.getElementById("status").textContent = "Indisponible";
      root.getElementById("summary").textContent =
        "Capteur indice de dérive introuvable.";
      root.getElementById("chart").innerHTML = `<div class="empty">Pas de série à tracer.</div>`;
      return;
    }
    const a = st.attributes || {};
    const status = a.status || "learning";
    root.getElementById("badge").className = `badge ${status}`;
    root.getElementById("status").textContent = a.status_label || status;
    root.getElementById("summary").textContent = a.summary || "";
    root.getElementById("index").textContent = this._fmt(st.state ?? a.index, 1);
    root.getElementById("anom").textContent = this._fmt(a.anomaly_score, 2);
    root.getElementById("f7").textContent = this._fmt(a.forecast_7d, 1);
    root.getElementById("days").textContent =
      a.days_to_threshold === 0 || a.days_to_threshold
        ? String(a.days_to_threshold)
        : "—";
    this._renderChart(a.history || [], a.forecast || []);
  }

  _renderChart(history, forecast) {
    const el = this.shadowRoot.getElementById("chart");
    const hist = (history || []).map((p) => ({ day: p.day, value: Number(p.value) }));
    const fut = (forecast || []).map((p) => ({ day: p.day, value: Number(p.value) }));
    if (!hist.length) {
      el.innerHTML = `<div class="empty">Pas encore assez de jours pour tracer la dérive.</div>`;
      return;
    }
    const all = [...hist, ...fut];
    const w = 640;
    const h = 220;
    const padL = 36;
    const padR = 12;
    const padT = 16;
    const padB = 28;
    const ymin = 0;
    const ymax = 100;
    const n = Math.max(all.length - 1, 1);
    const xAt = (i) => padL + (i / n) * (w - padL - padR);
    const yAt = (v) => padT + (1 - (v - ymin) / (ymax - ymin)) * (h - padT - padB);
    const line = (pts, startIdx) =>
      pts
        .map((p, i) => {
          const x = xAt(startIdx + i);
          const y = yAt(p.value);
          return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ");

    // Bridge history → forecast
    const forecastPath = [];
    if (fut.length) {
      forecastPath.push(hist[hist.length - 1]);
      forecastPath.push(...fut);
    }
    const y50 = yAt(50);
    const y70 = yAt(70);
    const grid = [0, 25, 50, 75, 100]
      .map((v) => {
        const y = yAt(v);
        return `<line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="var(--divider-color)" stroke-width="1"/>
          <text x="${padL - 6}" y="${y + 3}" text-anchor="end" font-size="10" fill="var(--secondary-text-color)">${v}</text>`;
      })
      .join("");

    const labels = [];
    const labelIdx = [0, Math.floor((all.length - 1) / 2), all.length - 1];
    for (const i of labelIdx) {
      if (!all[i]) continue;
      labels.push(
        `<text x="${xAt(i)}" y="${h - 8}" text-anchor="middle" font-size="10" fill="var(--secondary-text-color)">${String(all[i].day).slice(5)}</text>`
      );
    }

    el.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Graphique dérive et prévision">
        ${grid}
        <line x1="${padL}" y1="${y50}" x2="${w - padR}" y2="${y50}" stroke="#ef6c00" stroke-width="1.2" stroke-dasharray="4 3"/>
        <line x1="${padL}" y1="${y70}" x2="${w - padR}" y2="${y70}" stroke="#c62828" stroke-width="1.2" stroke-dasharray="4 3"/>
        <path d="${line(hist, 0)}" fill="none" stroke="var(--primary-color)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
        ${
          forecastPath.length
            ? `<path d="${line(forecastPath, hist.length - 1)}" fill="none" stroke="#fb8c00" stroke-width="2.2" stroke-dasharray="6 4" stroke-linecap="round"/>`
            : ""
        }
        ${hist.length ? `<circle cx="${xAt(hist.length - 1)}" cy="${yAt(hist[hist.length - 1].value)}" r="3.5" fill="var(--primary-color)"/>` : ""}
        ${labels.join("")}
      </svg>
    `;
  }

  static getStubConfig() {
    return { title: "Dérive & prévision" };
  }
}

customElements.define("okoha-drift-card", OkohaDriftCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "okoha-drift-card",
  name: "OkoHA Dérive",
  description: "Indice de dérive River + graphique de prévision",
});
