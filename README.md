# OkoHA

[![CI](https://github.com/bbrangeo/ha-okoha/actions/workflows/ci.yaml/badge.svg)](https://github.com/bbrangeo/ha-okoha/actions/workflows/ci.yaml)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Ökofen KPIs in Home Assistant** — daily energy, FIFO pellet cost, diagnostics, and River drift — from the Modbus entities you already have. Optional JSON Touch (`L_statetext`, flame, pump) when dual-mode is enabled.

Inspired by [`stawen/okovision` · `evol/evolution`](https://github.com/stawen/okovision/tree/evol/evolution) and [okovision-ha-api](https://github.com/nicouchot/okovision-ha-api) field semantics — without a PHP Okovision server.

Visual language for Lovelace cards: see [`DESIGN.md`](DESIGN.md).

## Features

**Today & cumul** — From midnight, OkoHA tracks burner hours/starts deltas, estimates pellets and useful kWh, computes DJU from outdoor min/max, intensity (g/DJU/m²), and useful power from modulation. Cumulatives (`cumul_kg`, `cumul_kwh`, `cumul_cycles`, `cumul_cout`) persist across days; yesterday is snapshotted at local midnight.

**FIFO pellet pricing** — Register deliveries (`day`, `quantity_kg`, `price_eur` = invoice total). Active lot price follows cumulative consumption ([okovision-ha-api §4](https://github.com/nicouchot/okovision-ha-api/tree/master#4-donn%C3%A9es-cumulatives-et-prix-du-pellet-fifo)): `prix_kg`, `prix_kwh`, daily cost. Card: `okoha-delivery-card`.

**Diagnostics (FR)** — Predictive checks inspired by pellematic-compact: short cycles, maintenance due (1800 h / 1 year), flow too low vs setpoint while pump is on, outdoor sensor sun bias, boiler fault (code 11) / error text. Service `okoha.maintenance_done`. Card: `okoha-diagnosis-card`.

**Drift (River)** — Online ML index 0–100 (OnlineOLS + DJU, fixed HST keys, quantile at day close). Anomaly status is based on the **previous closed day**; 7/14-day forecast on `okoha-drift-card`. Service `okoha.reset_drift_reference`.

**Dual mode** — Modbus remains the KPI source. Optional JSON Touch supplies readable status (`L_statetext`), flame temp, etc. Circuit pump can fall back via `binary_sensor.okofen_circuit_1_pompe_dual` when Modbus flaps.

**Lovelace** — `okoha-card` (today/cumul/FIFO view), delivery, diagnosis, drift. Design tokens: [`DESIGN.md`](DESIGN.md).

Pellet mass is **estimated** as `Δ burner hours × kg/h` (calibrate kg/h). Flame / feed-screw fouling are not on this Modbus map.

### Boiler FA status

Modbus `FA State` / `pe1.L_state` (V2.08): codes **13–99 = Off/standby**. OkoHA shows **99 → Attente** and prefers JSON `…_l_statetext` when dual mode is on.

## Install

### HACS

1. **HACS → Integrations → ⋮ → Custom repositories**
2. Add `https://github.com/bbrangeo/ha-okoha` (Integration)
3. Install **OkoHA**, restart Home Assistant
4. **Settings → Devices & services → Add integration → OkoHA**
5. Map Modbus sensors (defaults: `sensor.okofen_*`) — see **Modbus** below if you don’t have them yet

### Manual

Copy `custom_components/okoha` (and optionally `okoha_card` → `/config/www/`) then restart and add the integration.

### Modbus (Ökofen)

OkoHA does **not** talk to the boiler itself: it reads Home Assistant entities. The example map [`examples/modbus.yaml`](examples/modbus.yaml) creates the default `sensor.okofen_*` / `binary_sensor.okofen_circuit_1_pompe` set.

1. Copy the file into your HA config folder as `modbus.yaml`  
   (same directory as `configuration.yaml`, usually `/config/`).
2. Set the boiler IP:

```yaml
- name: okofen
  type: tcp
  host: 192.168.1.XX   # IP of the Pelletronic Touch / Modbus TCP
  port: 502
```

3. Include it from `configuration.yaml` (do **not** paste the whole map inline if you use `!include`):

```yaml
modbus: !include modbus.yaml
```

4. Check config (**Developer tools → YAML → Check configuration**), then restart Home Assistant.
5. Confirm entities exist (e.g. `sensor.okofen_heures_bruleur`, `sensor.okofen_modulation`, `sensor.okofen_etat_chaudiere_code`).
6. Add the **OkoHA** integration — leave the default entity mapping if you kept the `unique_id`s from the example.

Notes:

- On the Touch, Modbus must be enabled (Home Automation / interface V2.x). Register `1` = mode Home Automation when required by your firmware.
- Prefer a modest poll rate (`message_wait_milliseconds: 800`, pump `scan_interval: 120`) — the Ökofen TCP stack drops connections under load.
- Optional dual mode: keep this Modbus map for KPIs, and add JSON Touch (`oekofen_pellematic_compact`) for `L_statetext` / flame / pump text.

### Lovelace

Register the JS resources (HACS or `/local/okoha-*.js`), then:

```yaml
type: custom:okoha-card
title: OkoHA — aujourd’hui
```

```yaml
type: custom:okoha-delivery-card
title: Livraison pellets
```

```yaml
type: custom:okoha-diagnosis-card
title: Diagnostic chaudière
```

```yaml
type: custom:okoha-drift-card
title: Dérive & prévision
```

## Services

| Service | Role |
|---------|------|
| `okoha.recalculate_today` | Rebuild today’s bases from recorder since local midnight |
| `okoha.add_pellet_delivery` | FIFO lot (`day`, `quantity_kg`, `price_eur` = invoice total) |
| `okoha.clear_pellet_deliveries` | Wipe delivery ledger |
| `okoha.maintenance_done` | Reset maintenance counters |
| `okoha.reset_drift_reference` | Reset River drift baseline |

```yaml
service: okoha.add_pellet_delivery
data:
  day: "2025-05-23"
  quantity_kg: 1000
  price_eur: 300   # → 0.30 €/kg until 1000 kg consumed
```

## Formulas

| KPI | Formula |
|-----|---------|
| DJU | `max(0, Tref − (Text_max + Text_min) / 2)` |
| Pellets | `Δ burner hours × kg/h` |
| Energy | `kg × PCI × (efficiency / 100)` |
| Intensity | `(kg × 1000) / DJU / area` |
| Useful power | `P_nom × modulation% × efficiency%` |
| `prix_kwh` | `prix_kg / (PCI × efficiency / 100)` |

Defaults: PCI **4.9** kWh/kg · efficiency **89.5 %** · Tref **19 °C**.

## Diagnostics (FR)

| Check | Signal | Thresholds |
|-------|--------|------------|
| Short cycles | starts + burner hours (7 d avg) | notice >10/d or <60 min; inefficient >15 or <30 min |
| Maintenance due | hours since `maintenance_done` | 1800 h or 365 d |
| Low flow | flow vs setpoint + circuit pump | −5 K for 4 h |
| Outdoor sun | outdoor temp | >45 °C or +6 K/h, 3 d / 30 d |
| Fault / message | state code **11**, `erreur_1` | warning / fault |

## Source entities

| Entity role | Default |
|-------------|---------|
| Burner hours | `sensor.okofen_heures_bruleur` |
| Burner starts | `sensor.okofen_demarrages_bruleur` |
| Outdoor temp | `sensor.okofen_t_exterieure` |
| Modulation | `sensor.okofen_modulation` |
| Boiler state code | `sensor.okofen_etat_chaudiere_code` |
| Status text (optional) | `sensor.pellematic_json_pellematic_1_l_statetext` |
| Flow / setpoint / pump | `sensor.okofen_circuit_1_t_depart`, `…_consigne_depart`, `binary_sensor.okofen_circuit_1_pompe_dual` |
| Error | `sensor.okofen_erreur_1` |

Tune PCI / efficiency / kg/h via options or number entities.

## Development

```bash
uv sync --group dev
uv run pytest
uv run ruff check custom_components tests
```

## License

MIT © [bbrangeo](https://github.com/bbrangeo)
