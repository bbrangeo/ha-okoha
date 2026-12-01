/**
 * Form card to register a pellet delivery (FIFO pricing).
 * type: custom:okoha-delivery-card
 *
 * Calls: okoha.add_pellet_delivery
 *   day, quantity_kg, price_eur (total invoice)
 */
class OkohaDeliveryCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built) this._build();
    this._refreshPrices();
  }

  getCardSize() {
    return 4;
  }

  _today() {
    const d = new Date();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${d.getFullYear()}-${m}-${day}`;
  }

  _build() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const title = this._config.title || "Livraison pellets";
    this.shadowRoot.innerHTML = `
      <ha-card header="${title}">
        <style>
          .wrap { padding: 4px 16px 16px; display: grid; gap: 12px; }
          .row { display: grid; gap: 4px; }
          label { font-size: 0.8rem; opacity: 0.75; }
          input {
            width: 100%; box-sizing: border-box;
            border: 1px solid var(--divider-color);
            border-radius: 8px;
            padding: 10px 12px;
            background: var(--secondary-background-color);
            color: var(--primary-text-color);
            font: inherit;
          }
          .hint { font-size: 0.75rem; opacity: 0.65; }
          .actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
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
          .prices {
            display: grid; grid-template-columns: 1fr 1fr; gap: 8px;
          }
          .tile {
            background: var(--secondary-background-color);
            border-radius: 8px; padding: 8px 10px;
          }
          .tile .l { font-size: 0.7rem; opacity: 0.7; }
          .tile .v { font-weight: 600; margin-top: 2px; }
        </style>
        <div class="wrap">
          <div class="prices">
            <div class="tile"><div class="l">Prix lot actif</div><div class="v" id="prix_kg">—</div></div>
            <div class="tile"><div class="l">Prix énergie</div><div class="v" id="prix_kwh">—</div></div>
          </div>
          <div class="row">
            <label for="day">Date de livraison</label>
            <input id="day" type="date" />
          </div>
          <div class="row">
            <label for="qty">Quantité (kg)</label>
            <input id="qty" type="number" min="0.1" step="1" value="1000" />
          </div>
          <div class="row">
            <label for="price">Prix total (€)</label>
            <input id="price" type="number" min="0" step="0.01" value="300" />
            <div class="hint">Montant de la facture (pas le €/kg). Ex. 1000 kg / 300 € → 0,30 €/kg.</div>
          </div>
          <div class="actions">
            <button id="submit" type="button">Enregistrer la livraison</button>
            <button id="clear" class="secondary" type="button">Effacer les lots</button>
          </div>
          <div class="msg" id="msg"></div>
        </div>
      </ha-card>
    `;

    const day = this.shadowRoot.getElementById("day");
    day.value = this._today();

    this.shadowRoot.getElementById("submit").addEventListener("click", () => this._submit());
    this.shadowRoot.getElementById("clear").addEventListener("click", () => this._clear());
    this._built = true;
  }

  _state(id) {
    const s = this._hass?.states?.[id];
    if (!s || s.state === "unknown" || s.state === "unavailable") return "—";
    const u = s.attributes?.unit_of_measurement || "";
    return `${s.state}${u ? " " + u : ""}`;
  }

  _find(...parts) {
    const ids = Object.keys(this._hass?.states || {}).filter(
      (id) => id.startsWith("sensor.") && id.includes("okoha")
    );
    return ids.find((id) => parts.every((p) => id.includes(p))) || null;
  }

  _refreshPrices() {
    if (!this.shadowRoot || !this._hass) return;
    const kg =
      this._config.price_kg_entity ||
      this._find("prix_pellets") ||
      this._find("price_eur_per_kg");
    const kwh =
      this._config.price_kwh_entity ||
      this._find("prix_energie") ||
      this._find("price_eur_per_kwh");
    const elKg = this.shadowRoot.getElementById("prix_kg");
    const elKwh = this.shadowRoot.getElementById("prix_kwh");
    if (elKg) elKg.textContent = kg ? this._state(kg) : "—";
    if (elKwh) elKwh.textContent = kwh ? this._state(kwh) : "—";
  }

  _setMsg(text, kind) {
    const msg = this.shadowRoot.getElementById("msg");
    msg.className = `msg ${kind || ""}`;
    msg.textContent = text || "";
  }

  async _submit() {
    if (!this._hass) return;
    const day = this.shadowRoot.getElementById("day").value;
    const quantity_kg = Number(this.shadowRoot.getElementById("qty").value);
    const price_eur = Number(this.shadowRoot.getElementById("price").value);
    if (!day || !(quantity_kg > 0) || !(price_eur >= 0)) {
      this._setMsg("Renseigne date, quantité > 0 et prix ≥ 0.", "err");
      return;
    }
    const btn = this.shadowRoot.getElementById("submit");
    btn.disabled = true;
    this._setMsg("Enregistrement…");
    try {
      await this._hass.callService("okoha", "add_pellet_delivery", {
        day,
        quantity_kg,
        price_eur,
      });
      this._setMsg(
        `Livraison enregistrée : ${quantity_kg} kg / ${price_eur} € (${(price_eur / quantity_kg).toFixed(4)} €/kg).`,
        "ok"
      );
      this._refreshPrices();
    } catch (err) {
      this._setMsg(String(err?.message || err), "err");
    } finally {
      btn.disabled = false;
    }
  }

  async _clear() {
    if (!this._hass) return;
    if (!window.confirm("Effacer tous les lots FIFO enregistrés ?")) return;
    const btn = this.shadowRoot.getElementById("clear");
    btn.disabled = true;
    try {
      await this._hass.callService("okoha", "clear_pellet_deliveries", {});
      this._setMsg("Lots FIFO effacés.", "ok");
      this._refreshPrices();
    } catch (err) {
      this._setMsg(String(err?.message || err), "err");
    } finally {
      btn.disabled = false;
    }
  }

  static getStubConfig() {
    return { title: "Livraison pellets" };
  }
}

customElements.define("okoha-delivery-card", OkohaDeliveryCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "okoha-delivery-card",
  name: "OkoHA Delivery",
  description: "Formulaire livraison pellets (FIFO prix)",
});
