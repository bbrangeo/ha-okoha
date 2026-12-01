/**
 * OkoHA « today » card — mirrors okovision-ha-api action=today fields
 * via local OkoHA sensors (no PHP ha_api required).
 *
 * type: custom:okoha-card
 * title: optional
 * entities: optional map override
 */
class OkohaCard extends HTMLElement {
  setConfig(config) {
    if (!config) throw new Error("Invalid config");
    this._config = config;
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 7;
  }

  _ids() {
    const e = this._config.entities || {};
    const find = (...parts) => {
      const ids = Object.keys(this._hass?.states || {}).filter(
        (id) => id.startsWith("sensor.") && id.includes("okoha")
      );
      return ids.find((id) => parts.every((p) => id.includes(p))) || null;
    };
    return {
      date: e.date || null,
      status: e.status || find("statut") || find("status"),
      dju: e.dju || find("dju_jour") || find("dju_today"),
      conso_kg: e.conso_kg || find("pellets_jour") || find("pellets_kg_today"),
      conso_ecs_kg: e.conso_ecs_kg || find("pellets_ecs") || null,
      conso_kwh: e.conso_kwh || find("energie_jour") || find("energy_kwh_today"),
      nb_cycle: e.nb_cycle || find("cycles_jour") || find("cycles_today"),
      cumul_kg: e.cumul_kg || find("cumul_pellets") || find("cumul_kg"),
      cumul_kwh: e.cumul_kwh || find("cumul_energie") || find("cumul_kwh"),
      cumul_cycle: e.cumul_cycle || find("cumul_cycles"),
      cumul_cout: e.cumul_cout || find("cumul_cout") || find("cumul_cost"),
      prix_kg: e.prix_kg || find("prix_pellets") || find("price_eur_per_kg"),
      prix_kwh: e.prix_kwh || find("prix_energie") || find("price_eur_per_kwh"),
      cout_jour: e.cout_jour || find("cout_jour") || find("cost_eur_today"),
      tc_ext_max: e.tc_ext_max || find("text_max") || find("text_max_today"),
      tc_ext_min: e.tc_ext_min || find("text_min") || find("text_min_today"),
      g_dju: e.g_dju || find("g_dju") || find("g_per_dju"),
      power: e.power || find("puissance") || find("power_kw"),
      hours: e.hours || find("heures_bruleur_jour") || find("hours_today"),
      maintenance: e.maintenance || find("heures_depuis_entretien") || find("hours_since_maintenance"),
      silo_remains: e.silo_remains || find("silo_restant") || find("silo_remains"),
      silo_percent: e.silo_percent || find("silo_niveau") || find("silo_percent"),
      silo_capacity: e.silo_capacity || find("silo_capacite") || find("silo_capacity"),
      silo_fill: e.silo_fill || find("silo_remplissage") || find("last_fill"),
      ash_remains: e.ash_remains || find("cendrier_restant") || find("ashtray_remains"),
      ash_percent: e.ash_percent || find("cendrier_niveau") || find("ashtray_percent"),
      ash_needs: e.ash_needs || find("cendrier_plein") || find("needs_emptying"),
      ash_empty: e.ash_empty || find("cendrier_vidage") || find("last_empty"),
    };
  }

  _raw(id) {
    if (!id) return null;
    const s = this._hass?.states?.[id];
    if (!s) return null;
    const v = s.state;
    if (v === "unknown" || v === "unavailable" || v === "") return null;
    return v;
  }

  _num(id, digits = 1) {
    const v = this._raw(id);
    if (v === null) return "—";
    const n = Number(v);
    if (Number.isNaN(n)) return v;
    return n.toLocaleString("fr-FR", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
  }

  _unit(id) {
    return this._hass?.states?.[id]?.attributes?.unit_of_measurement || "";
  }

  _val(id, digits = 1, suffix = "") {
    const n = this._num(id, digits);
    if (n === "—") return "—";
    const u = suffix || this._unit(id);
    return u ? `${n} ${u}` : n;
  }

  _today() {
    const d = new Date();
    return d.toLocaleDateString("fr-FR", {
      weekday: "short",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
  }

  _tile(label, value) {
    return `<div class="tile"><div class="l">${label}</div><div class="v">${value}</div></div>`;
  }

  _section(title, tiles) {
    const body = tiles.filter(Boolean).join("");
    if (!body) return "";
    return `<div class="section"><div class="h">${title}</div><div class="grid">${body}</div></div>`;
  }

  _render() {
    if (!this._hass || !this._config) return;
    const id = this._ids();
    const hasSilo = !!(id.silo_remains || id.silo_percent);
    const hasAsh = !!(id.ash_remains || id.ash_percent || id.ash_needs);

    const today = [
      this._tile("DJU", this._val(id.dju, 2, "DJU")),
      this._tile("Pellet", this._val(id.conso_kg, 1, "kg")),
      id.conso_ecs_kg
        ? this._tile("Dont ECS", this._val(id.conso_ecs_kg, 1, "kg"))
        : "",
      this._tile("Énergie", this._val(id.conso_kwh, 1, "kWh")),
      this._tile("Cycles", this._val(id.nb_cycle, 0, "")),
      this._tile("Heures brûleur", this._val(id.hours, 1, "h")),
      this._tile("T° ext min", this._val(id.tc_ext_min, 1, "°C")),
      this._tile("T° ext max", this._val(id.tc_ext_max, 1, "°C")),
      this._tile("Intensité", this._val(id.g_dju, 2)),
      this._tile("Puissance", this._val(id.power, 1, "kW")),
      this._tile("Coût jour", this._val(id.cout_jour, 2, "€")),
      this._tile("Prix FIFO", this._val(id.prix_kg, 3, "€/kg")),
      this._tile("Prix kWh", this._val(id.prix_kwh, 4, "€/kWh")),
    ];

    const cumul = [
      this._tile("Cumul pellet", this._val(id.cumul_kg, 1, "kg")),
      this._tile("Cumul énergie", this._val(id.cumul_kwh, 1, "kWh")),
      this._tile("Cumul cycles", this._val(id.cumul_cycle, 0, "")),
      this._tile("Cumul coût", this._val(id.cumul_cout, 2, "€")),
    ];

    const silo = hasSilo
      ? [
          this._tile("Restant", this._val(id.silo_remains, 0, "kg")),
          this._tile("Niveau", this._val(id.silo_percent, 0, "%")),
          id.silo_capacity
            ? this._tile("Capacité", this._val(id.silo_capacity, 0, "kg"))
            : "",
          id.silo_fill ? this._tile("Dernier remplissage", this._raw(id.silo_fill) || "—") : "",
        ]
      : [];

    const ash = hasAsh
      ? [
          this._tile("Restant", this._val(id.ash_remains, 0, "kg")),
          this._tile("Remplissage", this._val(id.ash_percent, 0, "%")),
          id.ash_needs
            ? this._tile(
                "Vidange",
                this._raw(id.ash_needs) === "on" || this._raw(id.ash_needs) === "true"
                  ? "nécessaire"
                  : "ok"
              )
            : "",
          id.ash_empty ? this._tile("Dernier vidage", this._raw(id.ash_empty) || "—") : "",
        ]
      : [];

    const maint = [
      this._tile("Heures depuis entretien", this._val(id.maintenance, 1, "h")),
      this._tile("Statut chaudière", this._raw(id.status) || "—"),
    ];

    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <ha-card header="${this._config.title || "OkoHA — aujourd’hui"}">
        <style>
          :host {
            --okoha-ember: #e85d04;
            --okoha-gap: 8px;
            --okoha-section-gap: 14px;
            --okoha-radius: 8px;
          }
          .wrap { padding: 4px 16px 16px; display: grid; gap: var(--okoha-section-gap); }
          .meta {
            font-size: 0.8rem;
            color: color-mix(in srgb, var(--primary-text-color) 65%, transparent);
            padding-left: 10px;
            border-left: 3px solid var(--okoha-ember);
          }
          .section { display: grid; gap: var(--okoha-gap); }
          .h {
            font-size: 0.72rem; font-weight: 650;
            letter-spacing: 0.04em; text-transform: uppercase;
            color: color-mix(in srgb, var(--primary-text-color) 70%, transparent);
          }
          .grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: var(--okoha-gap);
          }
          @media (min-width: 700px) {
            .grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
          }
          .tile {
            background: var(--secondary-background-color);
            border-radius: var(--okoha-radius);
            padding: 10px 12px;
          }
          .l {
            font-size: 0.72rem;
            color: color-mix(in srgb, var(--primary-text-color) 65%, transparent);
          }
          .v {
            font-size: 1.05rem; font-weight: 650; margin-top: 2px;
            line-height: 1.2; word-break: break-word;
            color: var(--primary-text-color);
          }
          .note {
            font-size: 0.75rem; line-height: 1.35;
            color: color-mix(in srgb, var(--primary-text-color) 60%, transparent);
          }
        </style>
        <div class="wrap">
          <div class="meta">${this._today()} · today / cumul / FIFO</div>
          ${this._section("Jour", today)}
          ${this._section("Cumulatif", cumul)}
          ${hasSilo ? this._section("Silo", silo) : ""}
          ${hasAsh ? this._section("Cendrier", ash) : ""}
          ${this._section("Maintenance", maint)}
          ${
            !hasSilo && !hasAsh
              ? `<div class="note">Silo / cendrier : brancher OkoVision ha_api ou capteurs OkoHA dédiés.</div>`
              : ""
          }
        </div>
      </ha-card>
    `;
  }

  static getStubConfig() {
    return { title: "OkoHA — aujourd’hui" };
  }
}

customElements.define("okoha-card", OkohaCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "okoha-card",
  name: "OkoHA Card",
  description: "KPIs jour / cumul / prix FIFO (schéma API today)",
});
