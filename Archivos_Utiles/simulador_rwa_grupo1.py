import os
import time
import math
import random
import json
import numpy as np
import pandas as pd
import pulp
from collections import defaultdict
from graph_utils_print_v2 import GraphProcessor

# ==========================================================
# CONFIGURACIÓN GENERAL
# ==========================================================
NETWORK_FILE = "network.json"
DATOS_GENERALES = "datos_generales.csv"
DEMANDAS_BASE = "demandas_base_upgrade.csv"
DEMANDAS_REFEFO = "demandas_refefo.csv"

NUM_CANALES = 38  # Canales de 100 GHz de ancho de banda en la grilla ITU-T

# ANSI Colors para reportes premium
C_BLUE = "\033[94m"
C_GREEN = "\033[92m"
C_YELLOW = "\033[93m"
C_RED = "\033[91m"
C_CYAN = "\033[96m"
C_BOLD = "\033[1m"
C_END = "\033[0m"

# ==========================================================
# UTILIDADES DE PARSEO Y PROCESAMIENTO
# ==========================================================
def parse_path(path_str):
    return [n.strip() for n in path_str.split("->")]

def path_to_edges(path_nodes, gp):
    edges = []
    for i in range(len(path_nodes) - 1):
        u = gp.city_to_idx[gp._norm(path_nodes[i])]
        v = gp.city_to_idx[gp._norm(path_nodes[i + 1])]
        edges.append(tuple(sorted((u, v))))
    return edges

def build_segments(path_sequence, path_reg):
    if path_reg is None or pd.isna(path_reg):
        return [path_sequence]
    
    reg_nodes = [n.strip() for n in path_reg.split("->")]
    reg_set = set(reg_nodes)
    
    segments = []
    current_segment = []
    
    for node in path_sequence:
        current_segment.append(node)
        if node in reg_set and len(current_segment) > 1:
            segments.append(current_segment.copy())
            current_segment = [node]
            
    if len(current_segment) > 1:
        segments.append(current_segment)
        
    return segments

def select_shortest_feasible_path(group, gp):
    """Selecciona el primer camino físicamente factible (menor K_Path)"""
    group_sorted = group.sort_values("K_Path")
    feasible = group_sorted[(group_sorted["Direct_Feasible"] == True) | (group_sorted["Reg_Feasible"] == True)]
    if len(feasible) == 0:
        return None
    return feasible.iloc[0]

def get_all_feasible_paths(group, gp):
    """Retorna todos los caminos candidatos factibles para RWA."""
    feasible = group[(group["Direct_Feasible"] == True) | (group["Reg_Feasible"] == True)]
    return feasible.sort_values("K_Path")

# ==========================================================
# CÁLCULO DE MÉTRICAS ESPECTRALES
# ==========================================================
def calcular_metricas_enlace(state_array):
    """
    Calcula fragmentación, contigüidad y carga de un enlace.
    state_array: lista de booleanos (True=ocupado, False=libre)
    """
    total_slots = len(state_array)
    occupied_slots = sum(state_array)
    free_slots = total_slots - occupied_slots
    
    # Encontrar bloques libres contiguos
    blocks = []
    current_size = 0
    for val in state_array:
        if not val:  # Libre
            current_size += 1
        else:
            if current_size > 0:
                blocks.append(current_size)
                current_size = 0
    if current_size > 0:
        blocks.append(current_size)
        
    # Mayor bloque libre
    max_free_block = max(blocks) if blocks else 0
    
    # Contigüidad
    contiguity = max_free_block / free_slots if free_slots > 0 else 0.0
    
    # Fragmentación basada en tamaño de bloques (Publicación Científica Standard)
    if free_slots == 0 or len(blocks) <= 1:
        fragmentation = 0.0
    else:
        sum_squares = sum(b**2 for b in blocks)
        fragmentation = 1.0 - (sum_squares / (free_slots**2))
        
    return {
        "load": occupied_slots,
        "free": free_slots,
        "contiguity": contiguity,
        "fragmentation": fragmentation
    }

# ==========================================================
# CLASE CENTRAL DE SIMULACIÓN DE RED
# ==========================================================
class OpticalNetworkSimulator:
    def __init__(self, edges):
        self.edges = edges
        # Estado de ocupación: edge -> list de 38 elementos (True = ocupado, False = libre)
        self.network_state = {e: [False] * NUM_CANALES for e in edges}
        
    def reset(self):
        for e in self.edges:
            self.network_state[e] = [False] * NUM_CANALES
            
    def is_channel_free_on_path(self, edges, channel_idx):
        """Verifica si el canal 'channel_idx' está libre en todas las aristas del camino."""
        for e in edges:
            if self.network_state[e][channel_idx]:
                return False
        return True
    
    def assign_channel_on_path(self, edges, channel_idx):
        """Asigna el canal en el camino."""
        for e in edges:
            self.network_state[e][channel_idx] = True

    # ------------------------------------------------------
    # ALGORITMO 1: ALEATORIO (WA)
    # ------------------------------------------------------
    def run_random_wa(self, demands):
        self.reset()
        results = []
        
        for d in demands:
            edges = d["edges"]
            # Encontrar canales libres
            free_channels = [w for w in range(NUM_CANALES) if self.is_channel_free_on_path(edges, w)]
            
            if free_channels:
                chosen_w = random.choice(free_channels)
                self.assign_channel_on_path(edges, chosen_w)
                results.append({"demand_id": d["id"], "success": True, "path": d["path_nodes"], "channel": chosen_w + 1})
            else:
                results.append({"demand_id": d["id"], "success": False, "path": d["path_nodes"], "channel": None})
                
        return results

    # ------------------------------------------------------
    # ALGORITMO 2: FIRST-FIT (WA)
    # ------------------------------------------------------
    def run_first_fit_wa(self, demands):
        self.reset()
        results = []
        
        for d in demands:
            edges = d["edges"]
            assigned = False
            
            for w in range(NUM_CANALES):
                if self.is_channel_free_on_path(edges, w):
                    self.assign_channel_on_path(edges, w)
                    results.append({"demand_id": d["id"], "success": True, "path": d["path_nodes"], "channel": w + 1})
                    assigned = True
                    break
            
            if not assigned:
                results.append({"demand_id": d["id"], "success": False, "path": d["path_nodes"], "channel": None})
                
        return results

    # ------------------------------------------------------
    # ALGORITMO 3: MILP (PuLP-CBC) (WA)
    # ------------------------------------------------------
    def run_milp_wa(self, demands):
        self.reset()
        
        # Modelo LP
        prob = pulp.LpProblem("MILP_WA_Base", pulp.LpMaximize)
        
        # Variables de decisión
        # x[d, w] = 1 si la demanda d usa el canal w
        x = pulp.LpVariable.dicts("x", ((d["id"], w) for d in demands for w in range(NUM_CANALES)), cat="Binary")
        # y[d] = 1 si la demanda d es ruteada con éxito
        y = pulp.LpVariable.dicts("y", (d["id"] for d in demands), cat="Binary")
        
        # Función objetivo: Maximizar demandas ruteadas y penalizar canales de índice alto para compactar espectro
        prob += pulp.lpSum(y[d["id"]] for d in demands) - 0.001 * pulp.lpSum(w * x[d["id"], w] for d in demands for w in range(NUM_CANALES))
        
        # Restricción 1: Cada demanda usa a lo sumo 1 canal, y y[d] representa el éxito
        for d in demands:
            prob += pulp.lpSum(x[d["id"], w] for w in range(NUM_CANALES)) == y[d["id"]]
            
        # Restricción 2: Un canal óptico w puede ser usado a lo sumo por 1 demanda en cada enlace e
        for e in self.edges:
            for w in range(NUM_CANALES):
                demands_on_edge = [d for d in demands if e in d["edges"]]
                if demands_on_edge:
                    prob += pulp.lpSum(x[d["id"], w] for d in demands_on_edge) <= 1
                    
        # Resolver con CBC y límite de tiempo de 30 segundos
        prob.solve(pulp.PULP_CBC_CMD(timeLimit=30, msg=False))
        
        results = []
        for d in demands:
            assigned_w = None
            for w in range(NUM_CANALES):
                if pulp.value(x[d["id"], w]) == 1:
                    assigned_w = w
                    break
            
            if assigned_w is not None:
                self.assign_channel_on_path(d["edges"], assigned_w)
                results.append({"demand_id": d["id"], "success": True, "path": d["path_nodes"], "channel": assigned_w + 1})
            else:
                results.append({"demand_id": d["id"], "success": False, "path": d["path_nodes"], "channel": None})
                
        return results

    # ==========================================================
    # ESCENARIOS RWA (TRÁFICO BASE + EXTRA)
    # ==========================================================
    
    # ------------------------------------------------------
    # ALGORITMO 4: RANDOM (RWA)
    # ------------------------------------------------------
    def run_random_rwa(self, demands_rwa):
        self.reset()
        results = []
        
        for d in demands_rwa:
            candidates = d["candidates"]
            free_options = []
            
            for k_idx, cand in enumerate(candidates):
                edges = cand["edges"]
                for w in range(NUM_CANALES):
                    if self.is_channel_free_on_path(edges, w):
                        free_options.append((cand, w))
            
            if free_options:
                chosen_cand, chosen_w = random.choice(free_options)
                self.assign_channel_on_path(chosen_cand["edges"], chosen_w)
                results.append({"demand_id": d["id"], "success": True, "path": chosen_cand["path_nodes"], "channel": chosen_w + 1})
            else:
                results.append({"demand_id": d["id"], "success": False, "path": candidates[0]["path_nodes"], "channel": None})
                
        return results

    # ------------------------------------------------------
    # ALGORITMO 5: FIRST-FIT (RWA)
    # ------------------------------------------------------
    def run_first_fit_rwa(self, demands_rwa):
        self.reset()
        results = []
        
        for d in demands_rwa:
            candidates = d["candidates"]
            assigned = False
            
            # Iterar primero por canal (para compactación espectral global) y luego por camino
            for w in range(NUM_CANALES):
                for cand in candidates:
                    edges = cand["edges"]
                    if self.is_channel_free_on_path(edges, w):
                        self.assign_channel_on_path(edges, w)
                        results.append({"demand_id": d["id"], "success": True, "path": cand["path_nodes"], "channel": w + 1})
                        assigned = True
                        break
                if assigned:
                    break
            
            if not assigned:
                results.append({"demand_id": d["id"], "success": False, "path": candidates[0]["path_nodes"], "channel": None})
                
        return results

    # ------------------------------------------------------
    # ALGORITMO 6: MILP (PuLP-CBC) (RWA) - OPTIMIZADO POR LOTES (BATCH SIZE = 25)
    # ------------------------------------------------------
    def run_milp_rwa(self, demands_rwa):
        self.reset()
        
        # Resolver en lotes pequeños (batch_size = 25) para garantizar tiempos de cómputo óptimos
        batch_size = 25
        results = []
        
        # Envoltorio para facilitar la asignación
        def is_free(path_edges, w):
            return all(not self.network_state[e][w] for e in path_edges)
            
        for b_idx in range(0, len(demands_rwa), batch_size):
            batch = demands_rwa[b_idx:b_idx+batch_size]
            prob = pulp.LpProblem(f"RWA_Batch_{b_idx}", pulp.LpMaximize)
            
            # Variables de decisión: creadas dinámicamente solo para combinaciones físicamente libres
            vars_dict = {}
            y = pulp.LpVariable.dicts("y", (d["id"] for d in batch), cat="Binary")
            
            for d in batch:
                for k, cand in enumerate(d["candidates"]):
                    for w in range(NUM_CANALES):
                        if is_free(cand["edges"], w):
                            vars_dict[(d["id"], k, w)] = pulp.LpVariable(f"x_{d['id']}_{k}_{w}", cat="Binary")
            
            # Función Objetivo: Maximizar demandas servidas compactando el espectro
            prob += pulp.lpSum(y[d["id"]] for d in batch) - 0.001 * pulp.lpSum(w * v for (d_id, k, w), v in vars_dict.items())
            
            # Restricciones
            # 1. Cada demanda usa a lo sumo 1 camino y 1 canal en el lote actual
            for d in batch:
                d_vars = [vars_dict[(d["id"], k, w)] for k in range(len(d["candidates"])) for w in range(NUM_CANALES) if (d["id"], k, w) in vars_dict]
                if d_vars:
                    prob += pulp.lpSum(d_vars) == y[d["id"]]
                else:
                    prob += y[d["id"]] == 0
            
            # 2. Exclusión mutua de espectro por enlace
            for e in self.edges:
                for w in range(NUM_CANALES):
                    active = []
                    for d in batch:
                        for k, cand in enumerate(d["candidates"]):
                            if e in cand["edges"] and (d["id"], k, w) in vars_dict:
                                active.append(vars_dict[(d["id"], k, w)])
                    if active:
                        prob += pulp.lpSum(active) <= 1
            
            # Resolver lote actual con CBC
            prob.solve(pulp.PULP_CBC_CMD(timeLimit=15, msg=False))
            
            # Aplicar asignaciones del lote al estado real de la red
            for d in batch:
                assigned = False
                for k, cand in enumerate(d["candidates"]):
                    for w in range(NUM_CANALES):
                        if (d["id"], k, w) in vars_dict and pulp.value(vars_dict[(d["id"], k, w)]) == 1:
                            self.assign_channel_on_path(cand["edges"], w)
                            results.append({"demand_id": d["id"], "success": True, "path": cand["path_nodes"], "channel": w + 1})
                            assigned = True
                            break
                    if assigned:
                        break
                if not assigned:
                    results.append({"demand_id": d["id"], "success": False, "path": d["candidates"][0]["path_nodes"], "channel": None})
                    
        return results

    # ------------------------------------------------------
    # EXTRACCIÓN DE MÉTRICAS COMPLETA
    # ------------------------------------------------------
    def obtener_metricas_red(self):
        loads = []
        contiguities = []
        fragmentations = []
        
        for e in self.edges:
            m = calcular_metricas_enlace(self.network_state[e])
            loads.append(m["load"])
            contiguities.append(m["contiguity"])
            fragmentations.append(m["fragmentation"])
            
        return {
            "load_max": max(loads),
            "load_min": min(loads),
            "load_avg": np.mean(loads),
            "load_var": max(loads) - min(loads),
            "contiguity_avg": np.mean(contiguities),
            "fragmentation_avg": np.mean(fragmentations),
            "enlaces_estado": {e: self.network_state[e].copy() for e in self.edges}
        }


# ==========================================================
# CÓDIGO DE EJECUCIÓN PRINCIPAL
# ==========================================================
def main():
    print(f"\n{C_BLUE}{C_BOLD}============================================================{C_END}")
    print(f"{C_BLUE}{C_BOLD}     SIMULADOR ÓPTICO DE WA Y RWA - GRUPO 1 (100 GHz){C_END}")
    print(f"{C_BLUE}{C_BOLD}============================================================{C_END}\n")
    
    # 1. Cargar Red y Grafo
    with open(NETWORK_FILE, "r", encoding="utf-8") as f:
        network_data = json.load(f)
        
    gp = GraphProcessor(network_data)
    
    # Lista de aristas físicas únicas
    edges = list(gp.edge_pairs)
    print(f"Grafo de REFEFO cargado con {C_GREEN}{gp.num_nodes}{C_END} nodos y {C_GREEN}{len(edges)}{C_END} enlaces bidireccionales únicos.")
    
    # 2. CARGAR Y PREPARAR DEMANDAS BASE (WA)
    print(f"\nCargando tráfico base actualizado ({DEMANDAS_BASE})...")
    df_base = pd.read_csv(DEMANDAS_BASE)
    grouped_base = df_base.groupby(["Iteración", "Source", "Destination"])
    
    demands_base_list = []
    d_counter = 1
    for (it, s, d), group in grouped_base:
        feasible_path_row = select_shortest_feasible_path(group, gp)
        if feasible_path_row is None:
            continue
        
        path_seq = parse_path(feasible_path_row["Path_Sequence"])
        path_edges = path_to_edges(path_seq, gp)
        
        demands_base_list.append({
            "id": f"DB_{d_counter:03d}",
            "iter": it,
            "src": s,
            "dst": d,
            "path_nodes": path_seq,
            "edges": path_edges,
            "gbps": feasible_path_row["Gbps"]
        })
        d_counter += 1
        
    print(f"Total de demandas base (WA) cargadas y factibles: {C_GREEN}{len(demands_base_list)}{C_END}")
    
    # 3. CARGAR Y PREPARAR DEMANDAS RWA (BASE + EXTRA)
    print(f"\nCargando demandas para escenario RWA ({DEMANDAS_REFEFO})...")
    df_refefo = pd.read_csv(DEMANDAS_REFEFO)
    
    # Filtrar iteraciones del 1 al 250 (50 base + 200 extras)
    rwa_iterations = sorted(df_refefo["Iteración"].unique())[:250]
    df_rwa = df_refefo[df_refefo["Iteración"].isin(rwa_iterations)]
    grouped_rwa = df_rwa.groupby(["Iteración", "Source", "Destination"])
    
    demands_rwa_list = []
    d_rwa_counter = 1
    for (it, s, d), group in grouped_rwa:
        feasible_candidates = get_all_feasible_paths(group, gp)
        if len(feasible_candidates) == 0:
            continue
            
        candidates_list = []
        for _, row in feasible_candidates.iterrows():
            path_seq = parse_path(row["Path_Sequence"])
            candidates_list.append({
                "k_path": row["K_Path"],
                "path_nodes": path_seq,
                "edges": path_to_edges(path_seq, gp)
            })
            
        demands_rwa_list.append({
            "id": f"DR_{d_rwa_counter:03d}",
            "iter": it,
            "src": s,
            "dst": d,
            "candidates": candidates_list,
            "gbps": feasible_candidates.iloc[0]["Gbps"]
        })
        d_rwa_counter += 1
        
    print(f"Total de demandas RWA (Base + 200 Extras) factibles: {C_GREEN}{len(demands_rwa_list)}{C_END}")
    
    # 4. INICIALIZAR SIMULADOR
    sim = OpticalNetworkSimulator(edges)
    
    # Dataframe para recopilar métricas finales
    metricas_base = []
    metricas_rwa = []
    
    # ==========================================================
    # SIMULACIÓN ESCENARIO 1: TRÁFICO BASE (WA)
    # ==========================================================
    print(f"\n{C_CYAN}--- INICIANDO ESCENARIO: TRÁFICO BASE (WA) ---{C_END}")
    
    # ------------------ ALEATORIO (WA) ------------------
    print("Ejecutando Asignación Aleatoria (Random WA)...")
    t0 = time.time()
    res_rand_wa = sim.run_random_wa(demands_base_list)
    t_rand_wa = time.time() - t0
    m_rand_wa = sim.obtener_metricas_red()
    blocked_rand_wa = sum(1 for r in res_rand_wa if not r["success"])
    pb_rand_wa = blocked_rand_wa / len(demands_base_list)
    
    # Guardar métricas enlace
    enlace_estado_rand_wa = m_rand_wa["enlaces_estado"]
    
    metricas_base.append({
        "Algoritmo": "Aleatorio",
        "Tiempo_Total_s": t_rand_wa,
        "Tiempo_Promedio_ms": (t_rand_wa / len(demands_base_list)) * 1000,
        "Bloqueos": blocked_rand_wa,
        "Prob_Bloqueo": pb_rand_wa,
        "Carga_Max": m_rand_wa["load_max"],
        "Carga_Min": m_rand_wa["load_min"],
        "Carga_Promedio": m_rand_wa["load_avg"],
        "Carga_Variacion": m_rand_wa["load_var"],
        "Contiguidad_Promedio": m_rand_wa["contiguity_avg"],
        "Fragmentacion_Promedio": m_rand_wa["fragmentation_avg"]
    })
    
    # ------------------ FIRST-FIT (WA) ------------------
    print("Ejecutando Asignación First-Fit (FF WA)...")
    t0 = time.time()
    res_ff_wa = sim.run_first_fit_wa(demands_base_list)
    t_ff_wa = time.time() - t0
    m_ff_wa = sim.obtener_metricas_red()
    blocked_ff_wa = sum(1 for r in res_ff_wa if not r["success"])
    pb_ff_wa = blocked_ff_wa / len(demands_base_list)
    
    enlace_estado_ff_wa = m_ff_wa["enlaces_estado"]
    
    metricas_base.append({
        "Algoritmo": "First-Fit",
        "Tiempo_Total_s": t_ff_wa,
        "Tiempo_Promedio_ms": (t_ff_wa / len(demands_base_list)) * 1000,
        "Bloqueos": blocked_ff_wa,
        "Prob_Bloqueo": pb_ff_wa,
        "Carga_Max": m_ff_wa["load_max"],
        "Carga_Min": m_ff_wa["load_min"],
        "Carga_Promedio": m_ff_wa["load_avg"],
        "Carga_Variacion": m_ff_wa["load_var"],
        "Contiguidad_Promedio": m_ff_wa["contiguity_avg"],
        "Fragmentacion_Promedio": m_ff_wa["fragmentation_avg"]
    })
    
    # ------------------ MILP (WA) ------------------
    print("Ejecutando Asignación MILP (PuLP + CBC WA)...")
    t0 = time.time()
    res_milp_wa = sim.run_milp_wa(demands_base_list)
    t_milp_wa = time.time() - t0
    m_milp_wa = sim.obtener_metricas_red()
    blocked_milp_wa = sum(1 for r in res_milp_wa if not r["success"])
    pb_milp_wa = blocked_milp_wa / len(demands_base_list)
    
    enlace_estado_milp_wa = m_milp_wa["enlaces_estado"]
    
    metricas_base.append({
        "Algoritmo": "MILP (CBC)",
        "Tiempo_Total_s": t_milp_wa,
        "Tiempo_Promedio_ms": (t_milp_wa / len(demands_base_list)) * 1000,
        "Bloqueos": blocked_milp_wa,
        "Prob_Bloqueo": pb_milp_wa,
        "Carga_Max": m_milp_wa["load_max"],
        "Carga_Min": m_milp_wa["load_min"],
        "Carga_Promedio": m_milp_wa["load_avg"],
        "Carga_Variacion": m_milp_wa["load_var"],
        "Contiguidad_Promedio": m_milp_wa["contiguity_avg"],
        "Fragmentacion_Promedio": m_milp_wa["fragmentation_avg"]
    })
    
    # ==========================================================
    # SIMULACIÓN ESCENARIO 2: TRÁFICO BASE + EXTRA (RWA)
    # ==========================================================
    print(f"\n{C_CYAN}--- INICIANDO ESCENARIO: TRÁFICO BASE + EXTRA (RWA) ---{C_END}")
    
    # ------------------ ALEATORIO (RWA) ------------------
    print("Ejecutando Ruteo y Asignación Aleatoria (Random RWA)...")
    t0 = time.time()
    res_rand_rwa = sim.run_random_rwa(demands_rwa_list)
    t_rand_rwa = time.time() - t0
    m_rand_rwa = sim.obtener_metricas_red()
    blocked_rand_rwa = sum(1 for r in res_rand_rwa if not r["success"])
    pb_rand_rwa = blocked_rand_rwa / len(demands_rwa_list)
    
    enlace_estado_rand_rwa = m_rand_rwa["enlaces_estado"]
    
    metricas_rwa.append({
        "Algoritmo": "Aleatorio",
        "Tiempo_Total_s": t_rand_rwa,
        "Tiempo_Promedio_ms": (t_rand_rwa / len(demands_rwa_list)) * 1000,
        "Bloqueos": blocked_rand_rwa,
        "Prob_Bloqueo": pb_rand_rwa,
        "Carga_Max": m_rand_rwa["load_max"],
        "Carga_Min": m_rand_rwa["load_min"],
        "Carga_Promedio": m_rand_rwa["load_avg"],
        "Carga_Variacion": m_rand_rwa["load_var"],
        "Contiguidad_Promedio": m_rand_rwa["contiguity_avg"],
        "Fragmentacion_Promedio": m_rand_rwa["fragmentation_avg"]
    })
    
    # ------------------ FIRST-FIT (RWA) ------------------
    print("Ejecutando Ruteo y Asignación First-Fit (FF RWA)...")
    t0 = time.time()
    res_ff_rwa = sim.run_first_fit_rwa(demands_rwa_list)
    t_ff_rwa = time.time() - t0
    m_ff_rwa = sim.obtener_metricas_red()
    blocked_ff_rwa = sum(1 for r in res_ff_rwa if not r["success"])
    pb_ff_rwa = blocked_ff_rwa / len(demands_rwa_list)
    
    enlace_estado_ff_rwa = m_ff_rwa["enlaces_estado"]
    
    metricas_rwa.append({
        "Algoritmo": "First-Fit",
        "Tiempo_Total_s": t_ff_rwa,
        "Tiempo_Promedio_ms": (t_ff_rwa / len(demands_rwa_list)) * 1000,
        "Bloqueos": blocked_ff_rwa,
        "Prob_Bloqueo": pb_ff_rwa,
        "Carga_Max": m_ff_rwa["load_max"],
        "Carga_Min": m_ff_rwa["load_min"],
        "Carga_Promedio": m_ff_rwa["load_avg"],
        "Carga_Variacion": m_ff_rwa["load_var"],
        "Contiguidad_Promedio": m_ff_rwa["contiguity_avg"],
        "Fragmentacion_Promedio": m_ff_rwa["fragmentation_avg"]
    })
    
    # ------------------ MILP (RWA) ------------------
    print("Ejecutando Ruteo y Asignación MILP (PuLP + CBC RWA)...")
    t0 = time.time()
    res_milp_rwa = sim.run_milp_rwa(demands_rwa_list)
    t_milp_rwa = time.time() - t0
    m_milp_rwa = sim.obtener_metricas_red()
    blocked_milp_rwa = sum(1 for r in res_milp_rwa if not r["success"])
    pb_milp_rwa = blocked_milp_rwa / len(demands_rwa_list)
    
    enlace_estado_milp_rwa = m_milp_rwa["enlaces_estado"]
    
    metricas_rwa.append({
        "Algoritmo": "MILP (CBC)",
        "Tiempo_Total_s": t_milp_rwa,
        "Tiempo_Promedio_ms": (t_milp_rwa / len(demands_rwa_list)) * 1000,
        "Bloqueos": blocked_milp_rwa,
        "Prob_Bloqueo": pb_milp_rwa,
        "Carga_Max": m_milp_rwa["load_max"],
        "Carga_Min": m_milp_rwa["load_min"],
        "Carga_Promedio": m_milp_rwa["load_avg"],
        "Carga_Variacion": m_milp_rwa["load_var"],
        "Contiguidad_Promedio": m_milp_rwa["contiguity_avg"],
        "Fragmentacion_Promedio": m_milp_rwa["fragmentation_avg"]
    })

    # ==========================================================
    # GUARDAR Y MOSTRAR RESULTADOS
    # ==========================================================
    df_base_res = pd.DataFrame(metricas_base)
    df_rwa_res = pd.DataFrame(metricas_rwa)
    
    df_base_res.to_csv("resultado_metricas_base.csv", index=False)
    df_rwa_res.to_csv("resultado_metricas_rwa.csv", index=False)
    
    # Exportar ocupación de enlaces detallado para First-Fit (estilo entregable)
    enlaces_base_data = []
    for e in edges:
        city1 = gp.cities[e[0]]
        city2 = gp.cities[e[1]]
        enlaces_base_data.append({
            "Enlace": f"{city1} - {city2}",
            "Canales_Ocupados": sum(enlace_estado_ff_wa[e]),
            "Canales_Libres": NUM_CANALES - sum(enlace_estado_ff_wa[e]),
            "Detalle_Canales": str([idx + 1 for idx, occ in enumerate(enlace_estado_ff_wa[e]) if occ])
        })
    df_enlaces_base = pd.DataFrame(enlaces_base_data)
    df_enlaces_base.to_csv("ocupacion_enlaces_base.csv", index=False)
    
    enlaces_rwa_data = []
    for e in edges:
        city1 = gp.cities[e[0]]
        city2 = gp.cities[e[1]]
        enlaces_rwa_data.append({
            "Enlace": f"{city1} - {city2}",
            "Canales_Ocupados": sum(enlace_estado_ff_rwa[e]),
            "Canales_Libres": NUM_CANALES - sum(enlace_estado_ff_rwa[e]),
            "Detalle_Canales": str([idx + 1 for idx, occ in enumerate(enlace_estado_ff_rwa[e]) if occ])
        })
    df_enlaces_rwa = pd.DataFrame(enlaces_rwa_data)
    df_enlaces_rwa.to_csv("ocupacion_enlaces_rwa.csv", index=False)
    
    # --- DISPLAY METRICS TABLES ---
    print(f"\n{C_YELLOW}{C_BOLD}============================================================{C_END}")
    print(f"{C_YELLOW}{C_BOLD}          RESULTADOS ESCENARIO 1: TRÁFICO BASE (WA){C_END}")
    print(f"{C_YELLOW}{C_BOLD}============================================================{C_END}")
    print(df_base_res.to_string(index=False))
    
    print(f"\n{C_YELLOW}{C_BOLD}============================================================{C_END}")
    print(f"{C_YELLOW}{C_BOLD}          RESULTADOS ESCENARIO 2: TRÁFICO BASE + EXTRA (RWA){C_END}")
    print(f"{C_YELLOW}{C_BOLD}============================================================{C_END}")
    print(df_rwa_res.to_string(index=False))
    print(f"{C_YELLOW}{C_BOLD}============================================================{C_END}\n")
    
    print(f"{C_GREEN}{C_BOLD}¡Simulaciones completadas y guardadas exitosamente!{C_END}")
    print(f"Los reportes de comparación y ocupación se exportaron a:")
    print(f"- 'resultado_metricas_base.csv' y 'resultado_metricas_rwa.csv'")
    print(f"- 'ocupacion_enlaces_base.csv' y 'ocupacion_enlaces_rwa.csv'\n")

if __name__ == "__main__":
    main()
