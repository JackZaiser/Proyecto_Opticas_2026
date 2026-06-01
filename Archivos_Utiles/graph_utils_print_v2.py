import numpy as np

# ==========================================================
# EMULADORES DE PYTORCH Y PYG (SIN DEPENDENCIAS)
# ==========================================================

class TensorMock:
    """Emulador de Tensor de PyTorch basado en NumPy."""
    def __init__(self, arr, dtype=None):
        if isinstance(arr, TensorMock):
            self.arr = arr.arr.copy()
        else:
            self.arr = np.array(arr, dtype=dtype)

    @property
    def shape(self):
        return self.arr.shape

    def t(self):
        return TensorMock(self.arr.T)

    def numpy(self):
        return self.arr

    def item(self):
        return self.arr.item()

    def __getitem__(self, key):
        res = self.arr[key]
        if isinstance(res, np.ndarray):
            return TensorMock(res)
        return res

    def __repr__(self):
        return f"TensorMock({self.arr.tolist()})"


class DataMock:
    """Emulador de la clase Data de PyTorch Geometric."""
    def __init__(self, x=None, edge_index=None, edge_attr=None):
        self.x = x
        self.edge_index = edge_index
        self.edge_attr = edge_attr


# ==========================================================
# PROCESADOR DE GRAFO PORTABLE
# ==========================================================

class GraphProcessor:
    def __init__(self, network_data):
        # ==========================================================
        # ROADMs → ciudades
        # ==========================================================
        self.roadms = [
            e["uid"] for e in network_data["elements"]
            if e.get("type") == "Roadm"
        ]

        if not self.roadms:
            self.roadms = [
                e["uid"] for e in network_data["elements"]
                if e.get("type") == "Transceiver"
            ]
            if not self.roadms:
                raise ValueError("No se encontraron ROADMs ni Transceivers")

        self.uid_to_city = {uid: self._clean_name(uid) for uid in self.roadms}
        self.cities = sorted(set(self.uid_to_city.values()))
        self.city_to_idx = {self._norm(city): i for i, city in enumerate(self.cities)}
        self.num_nodes = len(self.cities)

        # ==========================================================
        # EDGE_INDEX DESDE CONNECTIONS
        # ==========================================================
        connections = network_data.get("connections", [])
        edge_indices = []
        self.edge_pairs = set()

        for conn in connections:
            src_city = self._find_city_name(conn["from_node"], connections)
            tgt_city = self._find_city_name(conn["to_node"], connections)

            if src_city and tgt_city and self._norm(src_city) != self._norm(tgt_city):
                u = self.city_to_idx[self._norm(src_city)]
                v = self.city_to_idx[self._norm(tgt_city)]

                edge_indices.append([u, v])
                edge_indices.append([v, u])

                self.edge_pairs.add(tuple(sorted((u, v))))

        if edge_indices:
            # Eliminar duplicados de conexiones bilaterales
            arr = np.array(edge_indices, dtype=np.int64)
            unique_arr = np.unique(arr, axis=0)
            self.edge_index = TensorMock(unique_arr.T)
        else:
            self.edge_index = TensorMock(np.empty((2, 0), dtype=np.int64))

        # ==========================================================
        # EDGE ID
        # ==========================================================
        self.edge_to_id = {}
        for i in range(self.edge_index.shape[1]):
            u = int(self.edge_index[0, i])
            v = int(self.edge_index[1, i])
            self.edge_to_id[(u, v)] = i

        # ==========================================================
        # EXTRAER LONGITUDES DE FIBRAS
        # ==========================================================
        self.fiber_map = {}  # (city1, city2) -> length

        for elem in network_data["elements"]:
            if str(elem.get("type")).lower() != "fiber":
                continue

            uid = elem.get("uid", "")
            if "→" not in uid:
                continue

            try:
                path = uid.split("(")[1].split(")")[0]
                c1_raw, c2_raw = path.split("→")

                c1 = self._norm(c1_raw)
                c2 = self._norm(c2_raw)
            except Exception:
                continue

            params = elem.get("params", {})
            length = params.get("length", None)

            if length is None:
                continue

            key = tuple(sorted((c1, c2)))

            if key not in self.fiber_map:
                self.fiber_map[key] = []

            self.fiber_map[key].append(length)

        # promedio global (fallback)
        all_lengths = [l for v in self.fiber_map.values() for l in v]
        self.avg_length = np.mean(all_lengths) if len(all_lengths) > 0 else 80

        # ==========================================================
        # ASIGNAR LONGITUD A CADA EDGE
        # ==========================================================
        self.edge_length = {}

        for (u, v) in self.edge_pairs:
            city1 = self._norm(self.cities[u])
            city2 = self._norm(self.cities[v])

            key = tuple(sorted((city1, city2)))

            if key in self.fiber_map:
                length = np.mean(self.fiber_map[key])
            else:
                length = self.avg_length

            self.edge_length[(u, v)] = length

        # ==========================================================
        # EDGE ATTR
        # ==========================================================
        edge_attr = []

        for i in range(self.edge_index.shape[1]):
            u = int(self.edge_index[0, i])
            v = int(self.edge_index[1, i])

            key = tuple(sorted((u, v)))
            length = self.edge_length.get(key, self.avg_length)

            edge_attr.append([length])

        self.edge_attr = TensorMock(edge_attr, dtype=np.float32)

        # ==========================================================
        # NODE FEATURES (degree real)
        # ==========================================================
        neighbors = {i: set() for i in range(self.num_nodes)}

        for i in range(self.edge_index.shape[1]):
            u = int(self.edge_index[0, i])
            v = int(self.edge_index[1, i])
            neighbors[u].add(v)

        degree = np.array([len(neighbors[i]) for i in range(self.num_nodes)])

        self.node_features = TensorMock(
            degree.reshape(-1, 1),
            dtype=np.float32
        )

        # ==========================================================
        # PYG DATA EMULADO
        # ==========================================================
        self.data = DataMock(
            x=self.node_features,
            edge_index=self.edge_index,
            edge_attr=self.edge_attr
        )

        # ==========================================================
        # DEBUG IMPORTANTE
        # ==========================================================
        print("\n--- DEBUG LENGTH (PORTABLE NumPy) ---")
        print("Total edges:", len(self.edge_pairs))
        print("Edges con longitud real:", len(self.edge_length))
        print("Longitud promedio global:", round(self.avg_length, 2))

    # ==========================================================
    # MÉTODOS ORIGINALES
    # ==========================================================
    def get_edge_id(self, u, v):
        if (u, v) in self.edge_to_id:
            return self.edge_to_id[(u, v)]
        elif (v, u) in self.edge_to_id:
            return self.edge_to_id[(v, u)]
        else:
            raise KeyError(f"Edge ({u},{v}) no existe")

    def _clean_name(self, name):
        return str(name).replace("roadm", "").replace("trx", "").strip()

    def _norm(self, text):
        return (
            str(text)
            .strip()
            .upper()
            .replace(" ", "")
            .replace("_", "")
            .replace("-", "")
        )

    def _find_city_name(self, uid, connections):
        if uid in self.uid_to_city:
            return self.uid_to_city[uid]

        visited = {uid}
        curr = uid

        while True:
            next_nodes = [c["to_node"] for c in connections if c["from_node"] == curr]
            if not next_nodes:
                break

            curr = next_nodes[0]

            if curr in self.uid_to_city:
                return self.uid_to_city[curr]

            if curr in visited:
                break

            visited.add(curr)

        return None

    def print_stats(self):
        num_edges_bi = self.edge_index.shape[1] // 2
        print("-" * 30)
        print("Estadísticas del Grafo:")
        print(f"Total Nodos: {self.num_nodes}")
        print(f"Total Enlaces: {num_edges_bi}")
        print("Node feature: degree")
        print("Edge feature: length (km)")
        print("-" * 30)

    def get_edge_index(self):
        return self.edge_index

    def get_num_nodes(self):
        return self.num_nodes

    def get_edge_attr(self):
        return self.edge_attr

    def get_node_features(self):
        return self.node_features

    def get_data(self):
        return self.data

    def get_links_count(self):
        return self.edge_index.shape[1] // 2


# ==========================================================
# TEST CORRIDA LOCAL
# ==========================================================
if __name__ == "__main__":
    import json
    import os

    NETWORK_FILE = "network.json"

    print("\nEjecutando GraphProcessor Portable...\n")

    if os.path.exists(NETWORK_FILE):
        with open(NETWORK_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)

        processor = GraphProcessor(data)
        processor.print_stats()

        print("\n--- DEBUG ---")
        print("Node features shape:", processor.get_node_features().shape)
        print("Edge features shape:", processor.get_edge_attr().shape)

        print("\nEjemplo nodos:")
        for i in range(5):
            print(f"Nodo {i} degree:", processor.get_node_features()[i].item())

        print("\nEjemplo edges:")
        edge_index = processor.get_edge_index()
        edge_attr = processor.get_edge_attr()

        for i in range(0, min(10, edge_index.shape[1]), 2):
            u = int(edge_index[0, i])
            v = int(edge_index[1, i])
            length = edge_attr[i].item()
            print(f"Edge ({u},{v}) -> {length:.2f} km")
    else:
        print("No se encontró network.json")