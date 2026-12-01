# OkoVision for Home Assistant

Intégration HA (pattern SmartHRT) qui calcule des **KPIs type [Okovision `evol/evolution`](https://github.com/stawen/okovision/tree/evol/evolution)** à partir d’entités **Modbus Ökofen** déjà présentes dans Home Assistant.

> Ne nécessite **pas** le serveur PHP Okovision ni `ha_api.php`.  
> La conso pellets est **estimée** : `heures brûleur × kg/h` (à calibrer). Flamme / vis d’alimentation ne sont pas dans le Modbus HA.

## Formules

| KPI | Formule |
|-----|--------|
| DJU | `max(0, Tref − (Text_max + Text_min) / 2)` — **jour civil** |
| Pellets (kg) | `Δ heures brûleur × kg/h` |
| Énergie (kWh) | `kg × PCI × (rendement / 100)` — comme `energy.ts` evolution |
| g/DJU/m² | `(kg × 1000) / DJU / surface` |
| Puissance utile | `Pnom × modulation% × rendement%` |

Défauts : PCI **4,9** kWh/kg, rendement **89,5 %**, Tref **19 °C**.

## Installation (HACS)

1. HACS → Intégrations → dépôts personnalisés → `https://github.com/bbrangeo/ha-okovision`
2. Installer **OkoVision**, redémarrer HA
3. Paramètres → Appareils & services → Ajouter **OkoVision**
4. Pointer les entités Modbus (`sensor.okofen_heures_bruleur`, etc.)

### Carte Lovelace

Ajouter la ressource `/hacsfiles/ha-okovision/okovision-card.js` (ou le chemin local), puis :

```yaml
type: custom:okovision-card
title: Performance Ökofen
```

## Service

- `okovision.recalculate_today` — ré-ancre les compteurs du jour (remet les deltas à 0)

## Développement

```sh
python -m pytest tests/ -q
```

Déployer sur DietPi :

```sh
rsync -av custom_components/okovision/ root@HOST:/mnt/dietpi_userdata/homeassistant/custom_components/okovision/
```

Puis retirer le package YAML prototype `packages/okofen_kpi.yaml` pour éviter les doublons.

## Licence

MIT — © bbrangeo
