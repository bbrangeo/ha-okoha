# OkoHA

[![CI](https://github.com/bbrangeo/ha-okoha/actions/workflows/ci.yaml/badge.svg)](https://github.com/bbrangeo/ha-okoha/actions/workflows/ci.yaml)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Home Assistant integration that exposes **OkoHA-style KPIs** for an Ökofen pellet boiler, using entities you already have (typically Modbus).

Inspired by [`stawen/okovision` · `evol/evolution`](https://github.com/stawen/okovision/tree/evol/evolution) energy indicators — without a PHP Okovision server or `ha_api.php`.

## Features

- Config flow (same UX pattern as SmartHRT)
- Daily KPIs: boiler status, cycles, burner hours, pellets, useful energy, DJU, g/DJU/m²
- Yesterday snapshots after local midnight
- Calibration entities: PCI, efficiency, Tref, area, kg/h, nominal power
- Optional Lovelace card (`custom:okoha-card`)
- Service `okoha.recalculate_today`
- Cumulative ledger + **FIFO pellet pricing** (same model as [okovision-ha-api §4](https://github.com/nicouchot/okovision-ha-api/tree/master#4-donn%C3%A9es-cumulatives-et-prix-du-pellet-fifo)): `cumul_kg/kwh/cycles/cost`, `prix_kg`, `prix_kwh`, `coût jour`
- Services `okoha.add_pellet_delivery` / `okoha.clear_pellet_deliveries` (`price_eur` = total invoice)
- **Diagnostics & Predictive Warnings** (FR, inspired by [oekofen-pellematic-compact](https://github.com/dominikamann/oekofen-pellematic-compact#-diagnostics--predictive-warnings)): cycles courts, entretien dû (1800 h / 1 an), départ trop bas, sonde ext. au soleil, défaut / message chaudière — `sensor.okoha_diagnostic`, `binary_sensor.okoha_probleme_diagnostic`, `sensor.okoha_demarrages_jour`, `sensor.okoha_minutes_cycle`, `sensor.okoha_heures_depuis_entretien`, service `okoha.maintenance_done`
- **Dérive ML (River)** : indice 0–100 ajusté DJU (courbes d’attente apprises en ligne), vecteur HST fixe `{starts,runtime,flow}` dans `[0,1]`, apprentissage **1×/jour** à la clôture (gelé si alerte/anomalie), statut sur jours **clôturés**, quantile 99 % (≥30 j), schema v2 — card `custom:okoha-drift-card`

Pellet mass is **estimated** as `burner hours × kg/h` (calibrate `kg/h`). Flame / feed-screw are not available on the Modbus map used here. Fouling via flue-gas fan is **not** available on this Modbus map (skipped).

### FIFO deliveries

Lovelace card (formulaire) :

```yaml
type: custom:okoha-delivery-card
title: Livraison pellets
```

Ou service :

```yaml
service: okoha.add_pellet_delivery
data:
  day: "2025-05-23"
  quantity_kg: 1000
  price_eur: 300   # total → 0.30 €/kg until 1000 kg consumed
```

## Formulas

| KPI | Formula |
|-----|---------|
| DJU | `max(0, Tref − (Text_max + Text_min) / 2)` — calendar day |
| Pellets | `Δ burner hours × kg/h` |
| Energy | `kg × PCI × (efficiency / 100)` |
| Intensity | `(kg × 1000) / DJU / area` |
| Useful power | `P_nom × modulation% × efficiency%` |

Defaults: PCI **4.9** kWh/kg · efficiency **89.5 %** · Tref **19 °C**.

## Install

### HACS

1. **HACS → Integrations → ⋮ → Custom repositories**
2. Add `https://github.com/bbrangeo/ha-okoha` (category: Integration)
3. Install **OkoHA** and restart Home Assistant
4. **Settings → Devices & services → Add integration → OkoHA**
5. Map your Modbus sensors (defaults expect `sensor.okofen_*`)

### Manual

Copy `custom_components/okoha` into your HA `custom_components` folder, restart, then add the integration from the UI.

### Lovelace card

1. Add a resource pointing to `okoha-card.js` (HACS path or `/local/okoha-card.js`)
2. Card config:

```yaml
type: custom:okoha-card
title: Ökofen performance
```

Card diagnostic (alertes prédictives) :

```yaml
type: custom:okoha-diagnosis-card
title: Diagnostic chaudière
```

Card dérive / prévision (River) :

```yaml
type: custom:okoha-drift-card
title: Dérive & prévision
```

## Diagnostics (FR)

| Contrôle | Signal Modbus | Seuils |
|----------|---------------|--------|
| Cycles courts | démarrages + heures brûleur (moy. 7 j) | notice >10 dém/j ou <60 min ; inefficace >15 ou <30 min |
| Entretien dû | heures brûleur depuis « Entretien effectué » | 1800 h ou 365 j |
| Départ trop bas | T° départ vs consigne + pompe circuit | −5 K pendant 4 h |
| Sonde ext. soleil | T° extérieure | >45 °C ou +6 K/h, 3 j / 30 j |
| Défaut / message | code état 11, `erreur_1` | warning / fault |

## Configuration

| Source entity | Role |
|---------------|------|
| Burner hours | Daily runtime delta |
| Burner starts | Daily cycle count |
| Outdoor temperature | DJU (min/max of the day) |
| Modulation % | Instant useful power |
| Boiler status code | Human-readable FA status (0–12) |

Tune PCI / efficiency / kg/h under the integration options or via the number entities.

## Development

```bash
uv sync --group dev
uv run pytest
uv run ruff check custom_components tests
```

## License

MIT © [bbrangeo](https://github.com/bbrangeo)
