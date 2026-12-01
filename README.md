# OkoVision

[![CI](https://github.com/bbrangeo/ha-okovision/actions/workflows/ci.yaml/badge.svg)](https://github.com/bbrangeo/ha-okovision/actions/workflows/ci.yaml)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Home Assistant integration that exposes **Okovision-style KPIs** for an Ökofen pellet boiler, using entities you already have (typically Modbus).

Inspired by [`stawen/okovision` · `evol/evolution`](https://github.com/stawen/okovision/tree/evol/evolution) energy indicators — without a PHP Okovision server or `ha_api.php`.

## Features

- Config flow (same UX pattern as SmartHRT)
- Daily KPIs: boiler status, cycles, burner hours, pellets, useful energy, DJU, g/DJU/m²
- Yesterday snapshots after local midnight
- Calibration entities: PCI, efficiency, Tref, area, kg/h, nominal power
- Optional Lovelace card (`custom:okovision-card`)
- Service `okovision.recalculate_today`

Pellet mass is **estimated** as `burner hours × kg/h` (calibrate `kg/h`). Flame / feed-screw are not available on the Modbus map used here.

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
2. Add `https://github.com/bbrangeo/ha-okovision` (category: Integration)
3. Install **OkoVision** and restart Home Assistant
4. **Settings → Devices & services → Add integration → OkoVision**
5. Map your Modbus sensors (defaults expect `sensor.okofen_*`)

### Manual

Copy `custom_components/okovision` into your HA `custom_components` folder, restart, then add the integration from the UI.

### Lovelace card

1. Add a resource pointing to `okovision-card.js` (HACS path or `/local/okovision-card.js`)
2. Card config:

```yaml
type: custom:okovision-card
title: Ökofen performance
```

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
python -m pytest tests/ -q
```

## License

MIT © [bbrangeo](https://github.com/bbrangeo)
