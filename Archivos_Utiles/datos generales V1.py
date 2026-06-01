import json
import pandas as pd

# ==========================================================
# ARCHIVOS
# ==========================================================
NETWORK_JSON = "network.json"
EQUIPMENT_JSON = "equipment.json"
DEMANDAS_CSV = "demandas_refefo.csv"
OUTPUT_CSV = "datos_generales.csv"


# ==========================================================
# GRAPH PROCESSOR
# ==========================================================
from graph_utils_print_v2 import GraphProcessor


# ==========================================================
# FUNCIÓN PRINCIPAL
# ==========================================================
def generar_datos_config():

    data_out = []

    # ======================================================
    # 1. NETWORK
    # ======================================================
    with open(NETWORK_JSON, "r", encoding="utf-8") as f:
        net_data = json.load(f)

    gp = GraphProcessor(net_data)

    links_max = gp.get_links_count()
    n_trx = len([e for e in net_data["elements"] if e.get("type") == "Transceiver"])

    data_out.append(["NODES_max", int(n_trx)])
    data_out.append(["LINKS_max", int(links_max)])

    # ---- length_min / max ----
    fiber_lengths = [
        float(e["params"]["length"])
        for e in net_data["elements"]
        if e.get("type") == "Fiber" and "length" in e.get("params", {})
    ]

    length_min = min(fiber_lengths) if fiber_lengths else 0
    length_max = max(fiber_lengths) if fiber_lengths else 0

    data_out.append(["length_min", length_min])
    data_out.append(["length_max", length_max])

    # ======================================================
    # 2. EQUIPMENT
    # ======================================================
    with open(EQUIPMENT_JSON, "r", encoding="utf-8") as f:
        eq_data = json.load(f)

    # ---- SI ----
    si = eq_data.get("SI", [{}])[0]
    si_fmin = si.get("f_min", 0)
    si_fmax = si.get("f_max", 0)

    tx_list = eq_data.get("Transceiver", [])

    tx_fmins, tx_fmaxs = [], []

    # Lista 1:1 de modos (CLAVE)
    tx_modes = []

    for tx in tx_list:

        freq = tx.get("frequency", {})
        if "min" in freq:
            tx_fmins.append(freq["min"])
        if "max" in freq:
            tx_fmaxs.append(freq["max"])

        for mode in tx.get("mode", []):

            fmt = mode.get("format", None)
            br = mode.get("bit_rate", None)
            osnr = mode.get("OSNR", None)
            spacing = mode.get("min_spacing", None)

            if fmt and br and osnr and spacing:

                # Convertir a Gbps si viene en bps
                if br > 1e6:
                    br_gbps = br / 1e9
                else:
                    br_gbps = br

                tx_modes.append({
                    "format": fmt,
                    "bitrate": br_gbps,
                    "osnr": osnr,
                    "spacing": spacing
                })

    # Ordenar por bitrate (clave para consistencia)
    tx_modes = sorted(tx_modes, key=lambda x: x["bitrate"])

    tx_fmin = min(tx_fmins) if tx_fmins else 0
    tx_fmax = max(tx_fmaxs) if tx_fmaxs else 0

    f_min_efectiva = max(si_fmin, tx_fmin)
    f_max_efectiva = min(si_fmax, tx_fmax)

    tot_spectrum = f_max_efectiva - f_min_efectiva
    SLOT_WIDTH = 12.5e9
    tot_slots = int(round(tot_spectrum / SLOT_WIDTH))

    data_out.extend([
        ["SI_fmin", si_fmin],
        ["SI_fmax", si_fmax],
        ["TX_fmin", tx_fmin],
        ["TX_fmax", tx_fmax],
        ["F_MIN_EFECTIVA", f_min_efectiva],
        ["F_MAX_EFECTIVA", f_max_efectiva],
        ["TOT_SPECTRUM", tot_spectrum],
        ["SLOT_WIDTH", SLOT_WIDTH],
        ["TOT_SLOTS", tot_slots],
    ])

    # ======================================================
    # 2.X TRANSCEIVERS (FORMATO SECUENCIAL)
    # ======================================================
    for i, tx in enumerate(tx_modes, start=1):

        data_out.append([f"Transceiver_{i}", tx["format"]])
        data_out.append([f"Gbps_{i}", tx["bitrate"]])
        data_out.append([f"OSNR_{i}", tx["osnr"]])
        data_out.append([f"Ancho_Espectral_{i}", tx["spacing"]])

    # ======================================================
    # 3. DEMANDAS
    # ======================================================
    df = pd.read_csv(DEMANDAS_CSV)

    data_out.extend([
        ["GBPS_min", df["Gbps"].min()],
        ["GBPS_max", df["Gbps"].max()],
        ["K_max", int(df["K_Path"].max())],
        ["ITER_max", int(df["Iteración"].max())],
    ])

    if "Path_Sequence" in df.columns:
        max_hops = df["Path_Sequence"].str.split(" -> ").str.len().max()
        data_out.append(["Cant_max_Nodes_Path_Sequence", int(max_hops)])

    # ======================================================
    # EXPORT
    # ======================================================
    df_out = pd.DataFrame(data_out, columns=["Variable", "Valor"])
    df_out.to_csv(OUTPUT_CSV, index=False)

    # ======================================================
    # PRINT COMPLETO
    # ======================================================
    print("\n" + "=" * 60)
    print("VARIABLES GENERADAS EN datos_generales.csv")
    print("=" * 60)

    for var, val in data_out:
        print(f"{var:25s} : {val}")

    print("=" * 60 + "\n")


# ==========================================================
# MAIN
# ==========================================================
if __name__ == "__main__":
    generar_datos_config()