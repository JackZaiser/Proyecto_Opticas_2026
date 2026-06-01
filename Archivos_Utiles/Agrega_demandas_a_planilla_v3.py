import json
import random
import networkx as nx
import io
import re
import os
import sys
import copy
import tempfile
import pandas as pd
from contextlib import redirect_stdout

# --- Configuración de entorno ---
venv_site = os.path.join(sys.prefix, 'lib', 'python3.12', 'site-packages')
if venv_site not in sys.path:
    sys.path.append(venv_site)

from gnpy.tools.cli_examples import transmission_main_example

# ==========================================================
# CONFIGURACIÓN
# ==========================================================

NETWORK_JSON = "network.json"
EQUIPMENT_JSON = "equipment.json"
OUTPUT_FILE = "demandas_refefo.csv"

K_PATHS = 5
ITERATIONS = 1000
SAVE_EVERY = 20
PENALIDAD_DISJOINT = 500.0


# ==========================================================
# UTILIDADES
# ==========================================================

def clean(name):
    """Limpia nombres para visualización y CSV."""
    return str(name).replace("roadm ", "").replace("trx ", "").strip()


def extract_gsnr(output_text):
    """Extrae el valor GSNR del output de GNPy."""
    matches = re.findall(r"GSNR \(0\.1nm, dB\):\s+([0-9.]+)", output_text)
    return float(matches[-1]) if matches else None


def sanitize_network(net):
    """Asegura consistencia en los ROADMs del JSON recortado."""
    valid_uids = {e["uid"] for e in net["elements"]}
    for e in net["elements"]:
        if e["type"] == "Roadm":
            params = e.get("params", {})
            for key in ["per_degree_pch_out_db", "per_degree_power_targets"]:
                if key in params:
                    params[key] = {k: v for k, v in params[key].items() if k in valid_uids}


def clean_path(path_list):
    """Filtra la secuencia para mostrar solo nodos lógicos."""
    cleaned = []
    for n in path_list:
        if any(x in n.lower() for x in ["fiber", "edfa", "span"]):
            continue
        name = clean(n)
        if not cleaned or cleaned[-1] != name:
            cleaned.append(name)
    return cleaned


# ==========================================================
# RESUME EFICIENTE
# ==========================================================

def get_last_iteration(file):
    """Determina la última iteración sin cargar el archivo completo."""
    if not os.path.exists(file):
        return 0
    try:
        with open(file, 'rb') as f:
            f.seek(0, os.SEEK_END)
            if f.tell() < 100: return 0
            f.seek(-2048, os.SEEK_END)
            lines = f.readlines()
            last_line = lines[-1].decode().strip()
            return int(last_line.split(",")[0])
    except Exception:
        return 0


# ==========================================================
# MOTOR GNPY (SIN CACHE)
# ==========================================================

def run_gnpy_on_path(path_elements, start_trx, end_trx, all_elements, all_connections):
    """Ejecuta simulación física directa en cada llamada."""
    used_uids = set(path_elements + [start_trx, end_trx])

    network_trimmed = {
        "elements": [copy.deepcopy(all_elements[u]) for u in used_uids if u in all_elements],
        "connections": [c for c in all_connections if c["from_node"] in used_uids and c["to_node"] in used_uids]
    }

    sanitize_network(network_trimmed)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".json", mode="w", encoding="utf-8") as tmp_file:
        json.dump(network_trimmed, tmp_file)
        tmp_path = tmp_file.name

    buffer = io.StringIO()
    args = ["--equipment", EQUIPMENT_JSON, tmp_path, start_trx, end_trx]

    try:
        with redirect_stdout(buffer):
            transmission_main_example(args)
    except SystemExit:
        pass

    gsnr_val = extract_gsnr(buffer.getvalue())

    if os.path.exists(tmp_path):
        os.unlink(tmp_path)

    return gsnr_val


# ==========================================================
# REGENERACIÓN Y RUTAS
# ==========================================================

def optimize_regeneration(full_path, target_osnr, all_elements, all_connections):
    """Calcula la ubicación de regeneradores si la señal es insuficiente."""
    roadms_trx = [
        n for n in full_path
        if all_elements[n]["type"] == "Roadm" and f"trx {clean(n)}" in all_elements
    ]

    if len(roadms_trx) < 2:
        return 0, [], False

    current_idx = 0
    reg_nodes = [clean(roadms_trx[0])]
    path_possible = True

    while current_idx < len(roadms_trx) - 1:
        best_idx = None
        for next_idx in range(len(roadms_trx) - 1, current_idx, -1):
            gsnr = run_gnpy_on_path(
                full_path,
                f"trx {clean(roadms_trx[current_idx])}",
                f"trx {clean(roadms_trx[next_idx])}",
                all_elements, all_connections
            )
            if gsnr is not None and gsnr >= target_osnr:
                best_idx = next_idx
                break

        if best_idx is None:
            path_possible = False
            best_idx = current_idx + 1

        reg_nodes.append(clean(roadms_trx[best_idx]))
        current_idx = best_idx

    return len(reg_nodes) - 2, reg_nodes, path_possible


def k_shortest_paths_incremental(G_original, source, target, K=5):
    """Encuentra K caminos disjuntos mediante penalización de aristas."""
    G = G_original.copy()
    paths = []
    seen = set()

    for _ in range(K):
        try:
            path = nx.shortest_path(G, source, target, weight="weight")
        except nx.NetworkXNoPath:
            break

        t = tuple(path)
        if t in seen: break
        paths.append(path)
        seen.add(t)

        for u, v in zip(path[:-1], path[1:]):
            if G.has_edge(u, v):
                G[u][v]["weight"] += PENALIDAD_DISJOINT
    return paths


# ==========================================================
# GUARDADO APPEND-ONLY
# ==========================================================

def save_batch(rows):
    """Agrega datos al CSV de forma eficiente."""
    if not rows: return
    df = pd.DataFrame(rows)
    file_exists = os.path.isfile(OUTPUT_FILE)
    df.to_csv(OUTPUT_FILE, mode='a', index=False, header=not file_exists)
    print(f"[I/O] +{len(rows)} filas añadidas al dataset.")


# ==========================================================
# MAIN
# ==========================================================

def main():
    start_iter = get_last_iteration(OUTPUT_FILE) + 1
    print(f"[SISTEMA] Iniciando desde iteración: {start_iter}")

    with open(NETWORK_JSON) as f:
        network_data = json.load(f)
    with open(EQUIPMENT_JSON) as f:
        equipment_data = json.load(f)

    all_elements = {e["uid"]: e for e in network_data["elements"]}
    all_connections = network_data["connections"]
    trx_modes = equipment_data["Transceiver"][0]["mode"]

    G = nx.DiGraph()
    for c in all_connections:
        G.add_edge(c["from_node"], c["to_node"], weight=float(c.get("length", 1)))

    trx_nodes = [e["uid"] for e in network_data["elements"] if e["uid"].startswith("trx ")]
    all_locations = sorted(set(clean_path(list(all_elements.keys()))))

    buffer_rows = []

    for iter_idx in range(start_iter, start_iter + ITERATIONS):
        src_trx, dst_trx = random.sample(trx_nodes, 2)

        # Selección dinámica de modo de transmisión
        weights = [m.get("probability", 1.0) for m in trx_modes]
        mode = random.choices(trx_modes, weights=weights, k=1)[0]

        target_osnr = mode["OSNR"]
        bitrate = round(mode["bit_rate"] / 1e9, 2)

        print(f"[{iter_idx}] {clean(src_trx)} -> {clean(dst_trx)} | {bitrate}G")
        paths = k_shortest_paths_incremental(G, src_trx, dst_trx, K=K_PATHS)

        for k_idx, path in enumerate(paths):
            clean_p = clean_path(path)
            gsnr_direct = run_gnpy_on_path(path, src_trx, dst_trx, all_elements, all_connections)
            direct_ok = (gsnr_direct is not None) and (gsnr_direct >= target_osnr)

            reg_count, reg_nodes, reg_ok = 0, [], False
            path_reg_final = " -> ".join(clean_p)

            if not direct_ok:
                reg_count, reg_nodes, reg_ok = optimize_regeneration(
                    path, target_osnr, all_elements, all_connections
                )
                path_reg_final = " -> ".join(reg_nodes)

            row = {
                "Iteración": iter_idx,
                "Source": clean(src_trx),
                "Destination": clean(dst_trx),
                "Gbps": bitrate,
                "K_Path": k_idx + 1,
                "GSNR_Direct": gsnr_direct,
                "Direct_Feasible": direct_ok,
                "Reg_Feasible": reg_ok,
                "Reg_Count": reg_count if not direct_ok else 0,
                "Path_Reg": path_reg_final,
                "Path_Sequence": " -> ".join(clean_p)
            }

            for loc in all_locations:
                row[f"Node_{loc}"] = 1 if loc in clean_p else 0
            buffer_rows.append(row)

        if iter_idx % SAVE_EVERY == 0:
            save_batch(buffer_rows)
            buffer_rows = []

    save_batch(buffer_rows)
    print("FIN: Proceso completado.")


if __name__ == "__main__":
    main()