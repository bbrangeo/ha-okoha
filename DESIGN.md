---
name: OkoHA
description: Lovelace cards for Ökofen pellet KPIs — ember on slate, data first
colors:
  ember: "#E85D04"
  ember-deep: "#C2410C"
  ash: "#1C1917"
  slag: "#292524"
  steel: "#A8A29E"
  bone: "#F5F5F4"
  ok: "#16A34A"
  warn: "#D97706"
  fault: "#DC2626"
  ha-surface: "var(--secondary-background-color)"
  ha-text: "var(--primary-text-color)"
  ha-muted: "color-mix(in srgb, var(--primary-text-color) 65%, transparent)"
  ha-card: "var(--ha-card-background, var(--card-background-color))"
typography:
  label:
    fontFamily: "var(--ha-font-family-body, system-ui, sans-serif)"
    fontSize: "0.72rem"
    fontWeight: 650
    letterSpacing: "0.04em"
  value:
    fontFamily: "var(--ha-font-family-body, system-ui, sans-serif)"
    fontSize: "1.05rem"
    fontWeight: 650
    lineHeight: 1.2
  meta:
    fontFamily: "var(--ha-font-family-body, system-ui, sans-serif)"
    fontSize: "0.8rem"
    fontWeight: 400
rounded:
  tile: "8px"
  badge: "10px"
  control: "8px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  section: "14px"
components:
  tile:
    backgroundColor: "{colors.ha-surface}"
    textColor: "{colors.ha-text}"
    rounded: "{rounded.tile}"
    padding: "10px 12px"
  badge-ok:
    backgroundColor: "color-mix(in srgb, {colors.ok} 18%, transparent)"
    textColor: "{colors.ok}"
    rounded: "{rounded.badge}"
    padding: "8px 12px"
  badge-warn:
    backgroundColor: "color-mix(in srgb, {colors.warn} 18%, transparent)"
    textColor: "{colors.warn}"
    rounded: "{rounded.badge}"
    padding: "8px 12px"
  badge-fault:
    backgroundColor: "color-mix(in srgb, {colors.fault} 18%, transparent)"
    textColor: "{colors.fault}"
    rounded: "{rounded.badge}"
    padding: "8px 12px"
  button-primary:
    backgroundColor: "var(--primary-color)"
    textColor: "var(--text-primary-color, #fff)"
    rounded: "{rounded.control}"
    padding: "10px 14px"
---

## Overview

OkoHA lives inside Home Assistant Lovelace. Cards must respect the active HA theme while carrying a quiet **pellet-boiler** identity: ash slate, ember accent, steel muted text. One job per card. Prefer dense KPI grids over marketing chrome.

Surfaces: `okoha-card` (today/cumul), `okoha-delivery-card`, `okoha-diagnosis-card`, `okoha-drift-card`.

## Colors

| Token | Role |
|-------|------|
| `ember` / `ember-deep` | Accent only — status highlight, sparkline, primary action on dark mockups |
| `ash` / `slag` | Marketing/docs dark backgrounds (not required inside HA) |
| `steel` | Secondary labels in static docs |
| `ok` / `warn` / `fault` | Diagnosis severity |
| HA theme vars | All live card surfaces, text, dividers |

Never introduce purple/indigo gradients or cream+terracotta as the brand pair.

## Typography

Inherit HA body fonts. Hierarchy is weight + opacity, not a second display face.

- Section titles: small, semibold, slight tracking, muted
- Values: ~1.05–1.15rem, semibold
- Meta line: 0.8rem, muted

## Layout

```
┌─ ha-card header ─────────────────────┐
│ meta (date · context)                │
│ SECTION                              │
│ ┌────┐ ┌────┐ ┌────┐                 │
│ │KPI │ │KPI │ │KPI │  2→3 columns    │
│ └────┘ └────┘ └────┘                 │
│ SECTION …                            │
└──────────────────────────────────────┘
```

- Padding: 4px 16px 16px inside card body
- Grid gap: 8px; section gap: 14px
- Mobile: 2 columns; ≥700px: 3 columns for KPI tiles
- No nested cards inside the hero KPI grid

## Elevation & Depth

Use HA card chrome only. Tiles are flat surfaces (`--secondary-background-color`), no multi-layer shadows or glow.

## Shapes

Radius 8px for tiles and controls, 10px for diagnosis badges. No pills (`rounded-full`) for status.

## Components

| Card | Purpose |
|------|---------|
| `okoha-card` | Today + cumul + optional silo/ash + maintenance |
| `okoha-delivery-card` | FIFO delivery form + live prix kg/kWh |
| `okoha-diagnosis-card` | Severity badge, metrics, findings, `maintenance_done` |
| `okoha-drift-card` | Drift index + SVG forecast |

Shared patterns: `.tile` / `.l` / `.v`, primary + secondary buttons, short `.msg` feedback.

## Do's and Don'ts

**Do**

- Prefer HA CSS variables so light/dark themes stay readable
- Show `—` for unknown/unavailable; never fake zeros for missing price/cost
- Keep section labels short (Jour, Cumulatif, Silo, Cendrier, Maintenance)
- Map FA code 99 / 13–98 as **Attente** (standby), not fault

**Don't**

- Purple-on-white SaaS gradients
- Stat strips or badge clusters in the first viewport of a card
- Emoji as status
- Hard-code light-theme hex for text/backgrounds inside Lovelace cards
