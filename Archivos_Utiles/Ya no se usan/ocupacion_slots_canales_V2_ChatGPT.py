import pandas as pd
import json
import math
from collections import defaultdict
from graph_utils_print_v2 import GraphProcessor

# ==========================================================
# CONFIG
# ==========================================================
NUM_DEMANDS = 50

INPUT_DEMANDS = "demandas_refefo.csv"
NETWORK_FILE = "network.json"
DATOS_GENERALES = "datos_generales.csv"

OUTPUT_FILE = "ocupacion_enlaces.csv"
OUTPUT_CHANNELS = "canales_ocupados.csv"
OUTPUT_SLOTS = "slots_ocupados.csv"

# ==========================================================
# UTILIDADES
# ==========================================================
def parse_path(path_str):

    return [
        n.strip()
        for n in path_str.split("->")
    ]


def norm(gp, x):

    return gp._norm(x)

# ==========================================================
# CARGAR DATOS GENERALES
# ==========================================================
def load_general_data():

    dg = pd.read_csv(DATOS_GENERALES)

    dg_dict = dict(
        zip(
            dg["Variable"],
            dg["Valor"]
        )
    )

    # ------------------------------------------------------
    # espectro total
    # ------------------------------------------------------
    TOT_SPECTRUM = float(
        dg_dict["TOT_SPECTRUM"]
    )

    # ------------------------------------------------------
    # ancho slot
    # ------------------------------------------------------
    SLOT_WIDTH = float(
        dg_dict["SLOT_WIDTH"]
    )

    # ------------------------------------------------------
    # total slots
    # ------------------------------------------------------
    TOT_SLOTS = int(
        float(
            dg_dict["TOT_SLOTS"]
        )
    )

    # ------------------------------------------------------
    # Gbps -> slots
    # ------------------------------------------------------
    slots_map = {}

    i = 1

    while True:

        gbps_key = f"Gbps_{i}"

        bw_key = (
            f"Ancho_Espectral_{i}"
        )

        if (
            gbps_key not in dg_dict
            or
            bw_key not in dg_dict
        ):
            break

        gbps = int(
            float(
                dg_dict[gbps_key]
            )
        )

        spectral_bw = float(
            dg_dict[bw_key]
        )

        n_slots = math.ceil(
            spectral_bw
            / SLOT_WIDTH
        )

        slots_map[gbps] = n_slots

        i += 1

    return (
        TOT_SPECTRUM,
        SLOT_WIDTH,
        TOT_SLOTS,
        slots_map
    )

# ==========================================================
# PATH -> EDGES
# ==========================================================
def path_to_edges(
    path_nodes,
    gp
):

    edges = []

    for i in range(
        len(path_nodes) - 1
    ):

        u = gp.city_to_idx[
            norm(
                gp,
                path_nodes[i]
            )
        ]

        v = gp.city_to_idx[
            norm(
                gp,
                path_nodes[i + 1]
            )
        ]

        edges.append((u, v))

    return edges

# ==========================================================
# SEGMENTOS CON REGENERACIÓN
# ==========================================================
def build_segments(
    path_sequence,
    path_reg
):

    if (
        path_reg is None
        or
        pd.isna(path_reg)
    ):

        return [path_sequence]

    reg_nodes = parse_path(
        path_reg
    )

    reg_set = set(reg_nodes)

    segments = []

    current_segment = []

    for node in path_sequence:

        current_segment.append(node)

        if (
            node in reg_set
            and
            len(current_segment) > 1
        ):

            segments.append(
                current_segment.copy()
            )

            current_segment = [node]

    if len(current_segment) > 1:

        segments.append(
            current_segment
        )

    return segments

# ==========================================================
# NETWORK STATE RSA REAL
# ==========================================================
class NetworkState:

    def __init__(
        self,
        total_slots,
        slots_map
    ):

        self.TOT_SLOTS = total_slots

        self.SLOTS_MAP = slots_map

        # --------------------------------------------------
        # edge -> occupied slots
        # --------------------------------------------------
        self.slot_occupancy = defaultdict(set)

        # --------------------------------------------------
        # edge -> slot -> gbps
        # --------------------------------------------------
        self.slot_state = defaultdict(dict)

        # --------------------------------------------------
        # edge -> channel_id -> info
        # --------------------------------------------------
        self.channel_state = defaultdict(dict)

        # --------------------------------------------------
        # contador canales
        # --------------------------------------------------
        self.channel_counter = 1

    # ======================================================
    # VERIFICAR BLOQUE LIBRE
    # ======================================================
    def is_block_free(
        self,
        edges,
        start_slot,
        n_slots
    ):

        end_slot = (
            start_slot
            + n_slots
            - 1
        )

        if end_slot > self.TOT_SLOTS:
            return False

        for e in edges:

            occupied = (
                self.slot_occupancy[e]
            )

            for s in range(
                start_slot,
                end_slot + 1
            ):

                if s in occupied:
                    return False

        return True

    # ======================================================
    # FIRST FIT RSA
    # ======================================================
    def find_contiguous_slots(
        self,
        edges,
        n_slots
    ):

        for start_slot in range(
            1,
            self.TOT_SLOTS
            - n_slots
            + 2
        ):

            if self.is_block_free(
                edges,
                start_slot,
                n_slots
            ):

                return start_slot

        return None

    # ======================================================
    # ASIGNAR SLOTS
    # ======================================================
    def assign_slots(
        self,
        edges,
        start_slot,
        n_slots,
        gbps
    ):

        gbps = int(gbps)

        end_slot = (
            start_slot
            + n_slots
            - 1
        )

        channel_id = (
            self.channel_counter
        )

        self.channel_counter += 1

        for e in edges:

            # ----------------------------------------------
            # guardar canal lógico
            # ----------------------------------------------
            self.channel_state[e][
                channel_id
            ] = {

                "Gbps": gbps,

                "Slot_Inicial":
                    start_slot,

                "Slot_Final":
                    end_slot
            }

            # ----------------------------------------------
            # guardar ocupación slot
            # ----------------------------------------------
            for s in range(
                start_slot,
                end_slot + 1
            ):

                self.slot_occupancy[e].add(s)

                self.slot_state[e][s] = gbps

# ==========================================================
# SELECCIÓN K PATH
# ==========================================================
def select_k_path(group):

    group = group.sort_values(
        "K_Path"
    )

    feasible = group[

        (
            group[
                "Direct_Feasible"
            ] == True
        )

        |

        (
            group[
                "Reg_Feasible"
            ] == True
        )
    ]

    if len(feasible) == 0:
        return None

    return feasible.iloc[0]

# ==========================================================
# MAIN
# ==========================================================
def main():

    # ======================================================
    # DATOS GENERALES
    # ======================================================
    (
        TOT_SPECTRUM,
        SLOT_WIDTH,
        TOT_SLOTS,
        SLOTS_MAP
    ) = load_general_data()

    # ======================================================
    # PRINT CONFIG
    # ======================================================
    print("\n==============================")
    print("CONFIGURACIÓN ESPECTRAL")
    print("==============================")

    print(
        "TOT_SPECTRUM:",
        TOT_SPECTRUM
    )

    print(
        "SLOT_WIDTH:",
        SLOT_WIDTH
    )

    print(
        "TOT_SLOTS:",
        TOT_SLOTS
    )

    print("\nSLOTS_MAP:")

    for k, v in SLOTS_MAP.items():

        print(
            f"{k} Gbps -> {v} slots"
        )

    # ======================================================
    # CARGAR RED
    # ======================================================
    with open(
        NETWORK_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        network_data = json.load(f)

    gp = GraphProcessor(
        network_data
    )

    edge_index = (
        gp.get_data()
        .edge_index
        .numpy()
    )

    edge_list = [

        (
            int(edge_index[0, i]),
            int(edge_index[1, i])
        )

        for i in range(
            edge_index.shape[1]
        )
    ]

    # ======================================================
    # NETWORK STATE
    # ======================================================
    net = NetworkState(
        TOT_SLOTS,
        SLOTS_MAP
    )

    # ======================================================
    # CARGAR DEMANDAS
    # ======================================================
    df = pd.read_csv(
        INPUT_DEMANDS
    )

    # ======================================================
    # VALIDAR VELOCIDADES
    # ======================================================
    print("\nValidando velocidades...")

    unknown_rates = set(
        df["Gbps"].dropna().unique()
    ) - set(SLOTS_MAP.keys())

    if len(unknown_rates) > 0:

        raise ValueError(
            f"\n[ERROR] Velocidades no "
            f"definidas en "
            f"datos_generales.csv:"
            f"\n{sorted(unknown_rates)}"
        )

    print("OK")

    grouped = df.groupby(
        [
            "Iteración",
            "Source",
            "Destination"
        ]
    )

    occ_log = []

    demand_counter = 0

    # ======================================================
    # LOOP DEMANDAS
    # ======================================================
    for (
        (it, s, d),
        group
    ) in grouped:

        if (
            demand_counter
            >= NUM_DEMANDS
        ):
            break

        row = select_k_path(group)

        if row is None:
            continue

        gbps = int(row["Gbps"])

        # ==================================================
        # VALIDAR Gbps
        # ==================================================
        if gbps not in SLOTS_MAP:

            raise ValueError(
                f"\n[ERROR] Gbps no "
                f"definido en "
                f"SLOTS_MAP: {gbps}\n"
                f"Verificar:\n"
                f"- datos_generales.csv\n"
                f"- demandas_refefo.csv\n"
            )

        n_slots = SLOTS_MAP[gbps]

        path_seq = parse_path(
            row["Path_Sequence"]
        )

        demand_success = True

        # ==================================================
        # DIRECTO
        # ==================================================
        if row["Direct_Feasible"]:

            edges = path_to_edges(
                path_seq,
                gp
            )

            start_slot = (
                net.find_contiguous_slots(
                    edges,
                    n_slots
                )
            )

            if start_slot is not None:

                net.assign_slots(
                    edges,
                    start_slot,
                    n_slots,
                    gbps
                )

            else:

                demand_success = False

        # ==================================================
        # REGENERACIÓN
        # ==================================================
        elif row["Reg_Feasible"]:

            segments = build_segments(
                path_seq,
                row["Path_Reg"]
            )

            for seg in segments:

                edges = path_to_edges(
                    seg,
                    gp
                )

                start_slot = (
                    net.find_contiguous_slots(
                        edges,
                        n_slots
                    )
                )

                if start_slot is not None:

                    net.assign_slots(
                        edges,
                        start_slot,
                        n_slots,
                        gbps
                    )

                else:

                    demand_success = False
                    break

        else:

            demand_success = False

        # ==================================================
        # SNAPSHOT
        # ==================================================
        snapshot = {

            "Iteración": it,

            "K_Path": int(
                row["K_Path"]
            ),

            "Gbps": gbps,

            "Slots_Necesarios":
                n_slots,

            "Asignada":
                int(demand_success)
        }

        for (u, v) in edge_list:

            edge_id = str(
                gp.get_edge_id(
                    u,
                    v
                )
            )

            occupied_slots = sorted(
                list(
                    net.slot_occupancy[
                        (u, v)
                    ]
                )
            )

            snapshot[edge_id] = (
                ",".join(
                    map(
                        str,
                        occupied_slots
                    )
                )
                if occupied_slots
                else ""
            )

        occ_log.append(snapshot)

        demand_counter += 1

    # ======================================================
    # DATAFRAME OCUPACION
    # ======================================================
    occ_df = pd.DataFrame(
        occ_log
    )

    edge_ids = [

        str(
            gp.get_edge_id(u, v)
        )

        for (u, v) in edge_list
    ]

    columns = [

        "Iteración",
        "K_Path",
        "Gbps",
        "Slots_Necesarios",
        "Asignada"

    ] + edge_ids

    occ_df = occ_df.reindex(
        columns=columns
    )

    # ======================================================
    # HEADERS
    # ======================================================
    header_names = [

        "Iteración",
        "K_Path",
        "Gbps",
        "Slots_Necesarios",
        "Asignada"

    ] + [

        f"{gp.cities[u]} - "
        f"{gp.cities[v]}"

        for (u, v) in edge_list
    ]

    header_ids = [
        "",
        "",
        "",
        "",
        ""
    ] + edge_ids

    header_df = pd.DataFrame(

        [
            header_names,
            header_ids
        ],

        columns=columns
    )

    final_df = pd.concat(
        [
            header_df,
            occ_df
        ],
        ignore_index=True
    )

    # ======================================================
    # EXPORT ocupacion_enlaces.csv
    # ======================================================
    final_df.to_csv(
        OUTPUT_FILE,
        index=False,
        header=False
    )

    # ======================================================
    # GENERAR canales_ocupados.csv
    # ======================================================
    max_channels = (
        net.channel_counter - 1
    )

    channel_rows = []

    for ch in range(
        1,
        max_channels + 1
    ):

        row = {"Canal": ch}

        for (u, v) in edge_list:

            edge_name = (
                f"{gp.cities[u]} - "
                f"{gp.cities[v]}"
            )

            info = (
                net.channel_state[
                    (u, v)
                ].get(ch, None)
            )

            if info is None:

                row[edge_name] = ""

            else:

                row[edge_name] = (
                    f'{info["Gbps"]}G '
                    f'[{info["Slot_Inicial"]}'
                    f'-{info["Slot_Final"]}]'
                )

        channel_rows.append(row)

    channels_df = pd.DataFrame(
        channel_rows
    )

    channels_df.to_csv(
        OUTPUT_CHANNELS,
        index=False
    )

    # ======================================================
    # GENERAR slots_ocupados.csv
    # ======================================================
    slot_rows = []

    for s in range(
        1,
        TOT_SLOTS + 1
    ):

        row = {"Slot": s}

        for (u, v) in edge_list:

            edge_name = (
                f"{gp.cities[u]} - "
                f"{gp.cities[v]}"
            )

            gbps = (
                net.slot_state[
                    (u, v)
                ].get(s, "")
            )

            row[edge_name] = gbps

        slot_rows.append(row)

    slots_df = pd.DataFrame(
        slot_rows
    )

    slots_df.to_csv(
        OUTPUT_SLOTS,
        index=False
    )

    # ======================================================
    # PRINTS
    # ======================================================
    print("\n==============================")
    print("ARCHIVOS GENERADOS")
    print("==============================")

    print(OUTPUT_FILE)
    print(OUTPUT_CHANNELS)
    print(OUTPUT_SLOTS)

# ==========================================================
# MAIN
# ==========================================================
if __name__ == "__main__":

    main()