/**
 * Minimal Lovelace card for OkoVision KPIs.
 * type: custom:okovision-card
 * entity_prefix: sensor.okovision_  (optional — auto from device name)
 */
class OkovisionCard extends HTMLElement {
  setConfig(config) {
    if (!config) throw new Error("Invalid config");
    this._config = config;
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  _state(id) {
    const s = this._hass?.states?.[id];
    return s ? s.state : "—";
  }

  _unit(id) {
    return this._hass?.states?.[id]?.attributes?.unit_of_measurement || "";
  }

  _render() {
    if (!this._hass || !this._config) return;
    const p = this._config.prefix || "sensor.okovision";
    // Prefer explicit entity map, else guess from common keys after first setup
    const e = this._config.entities || {};
    const pick = (key, fallback) => e[key] || fallback;

    const rows = [
      ["Statut", pick("status", null)],
      ["Cycles", pick("cycles", null)],
      ["Pellets", pick("pellets", null)],
      ["kWh", pick("energy", null)],
      ["DJU", pick("dju", null)],
      ["g/DJU/m²", pick("intensity", null)],
      ["Puissance", pick("power", null)],
    ];

    // Auto-discover if no entities map: find sensors containing keys
    if (!this._config.entities) {
      const ids = Object.keys(this._hass.states).filter((id) =>
        id.startsWith("sensor.") && id.includes("okovision")
      );
      const find = (...parts) =>
        ids.find((id) => parts.every((p) => id.includes(p))) || null;
      rows[0][1] = find("status") || find("statut");
      rows[1][1] = find("cycles_today") || find("cycles_jour");
      rows[2][1] = find("pellets_kg_today") || find("pellets");
      rows[3][1] = find("energy_kwh_today") || find("energie");
      rows[4][1] = find("dju_today") || find("dju");
      rows[5][1] = find("g_per_dju") || find("g_par_dju");
      rows[6][1] = find("power_kw") || find("puissance");
    }

    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <ha-card header="${this._config.title || "OkoVision"}">
        <style>
          .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; padding: 12px 16px 16px; }
          .tile { background: var(--secondary-background-color); border-radius: 8px; padding: 10px 12px; }
          .label { font-size: 0.75rem; opacity: 0.7; }
          .value { font-size: 1.15rem; font-weight: 600; margin-top: 2px; }
        </style>
        <div class="grid">
          ${rows
            .filter(([, id]) => id)
            .map(
              ([label, id]) => `
            <div class="tile">
              <div class="label">${label}</div>
              <div class="value">${this._state(id)} ${this._unit(id)}</div>
            </div>`
            )
            .join("")}
        </div>
      </ha-card>
    `;
  }

  static getConfigElement() {
    return document.createElement("hui-entity-card");
  }

  static getStubConfig() {
    return { title: "OkoVision", entities: {} };
  }
}

customElements.define("okovision-card", OkovisionCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "okovision-card",
  name: "OkoVision Card",
  description: "KPIs Ökofen type Okovision (Modbus)",
});
