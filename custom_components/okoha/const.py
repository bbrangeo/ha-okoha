"""Constants for the OkoHA integration."""

DOMAIN = "okoha"
PLATFORMS = ["sensor", "number", "binary_sensor"]

DATA_COORDINATOR = "coordinator"

CONF_NAME = "name"
CONF_BURNER_HOURS = "burner_hours_entity"
CONF_BURNER_STARTS = "burner_starts_entity"
CONF_OUTDOOR_TEMP = "outdoor_temp_entity"
CONF_MODULATION = "modulation_entity"
CONF_BOILER_STATE = "boiler_state_entity"
CONF_BOILER_STATUS_TEXT = "boiler_status_text_entity"
CONF_SCAN_INTERVAL = "scan_interval"
# Optional Modbus extras for Diagnostics & Predictive Warnings
CONF_FLOW_TEMP = "flow_temp_entity"
CONF_FLOW_SETPOINT = "flow_setpoint_entity"
CONF_CIRCUIT_PUMP = "circuit_pump_entity"
CONF_ERROR_1 = "error_1_entity"

DEFAULT_NAME = "OkoHA"
DEFAULT_SCAN_INTERVAL = 60
DEFAULT_PCI = 4.9
DEFAULT_EFFICIENCY = 89.5
DEFAULT_TREF = 19.0
DEFAULT_SURFACE_M2 = 120.0
DEFAULT_KG_PER_HOUR = 1.2
DEFAULT_NOMINAL_KW = 12.0

# Number entity keys stored in entry.options / coordinator
OPT_PCI = "pci_kwh_kg"
OPT_EFFICIENCY = "efficiency_pct"
OPT_TREF = "tref_c"
OPT_SURFACE = "surface_m2"
OPT_KG_PER_HOUR = "kg_per_hour"
OPT_NOMINAL_KW = "nominal_kw"

DEFAULT_SOURCE_ENTITIES = {
    CONF_BURNER_HOURS: "sensor.okofen_heures_bruleur",
    CONF_BURNER_STARTS: "sensor.okofen_demarrages_bruleur",
    CONF_OUTDOOR_TEMP: "sensor.okofen_t_exterieure",
    CONF_MODULATION: "sensor.okofen_modulation",
    CONF_BOILER_STATE: "sensor.okofen_etat_chaudiere_code",
    CONF_BOILER_STATUS_TEXT: "sensor.pellematic_json_pellematic_1_l_statetext",
    CONF_FLOW_TEMP: "sensor.okofen_circuit_1_t_depart",
    CONF_FLOW_SETPOINT: "sensor.okofen_circuit_1_consigne_depart",
    CONF_CIRCUIT_PUMP: "binary_sensor.okofen_circuit_1_pompe_dual",
    CONF_ERROR_1: "sensor.okofen_erreur_1",
}

# Modbus FA State / pe1.L_state (HomeAutomation V2.08 : 13..99 = Off).
# JSON L_statetext may say « Attente » or « Aus » for 99 — we keep Attente (FR).
BOILER_STATUS_MAP: dict[int, str] = {
    0: "Alim continue",
    1: "Démarrage",
    2: "Allumage",
    3: "Softstart",
    4: "Combustion",
    5: "Fin combustion",
    6: "Arrêt",
    7: "Aspiration",
    8: "Cendres",
    9: "Pellets",
    10: "Pellets switch",
    11: "Défaut",
    12: "Calibration",
    99: "Attente",
    150: "Verrouillage chaudière",
}

DEVICE_MANUFACTURER = "OkoHA"
DEVICE_MODEL = "Ökofen KPIs (Modbus)"
