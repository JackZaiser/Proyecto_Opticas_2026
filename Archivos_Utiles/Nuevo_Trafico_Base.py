import pandas as pd

# ==========================================================
# GENERADOR DE TRÁFICO BASE (GRUPO 1)
# ==========================================================

# 1. LEER EL ARCHIVO ORIGINAL DE LA CÁTEDRA
try:
    df_original = pd.read_csv("demandas_refefo.csv")
except FileNotFoundError:
    print("¡Error! No se encontró 'demandas_refefo.csv'. Verificá el nombre del archivo.")
    exit()

# 2. SELECCIONAR LAS PRIMERAS 50 DEMANDAS ÚNICAS (ITERACIONES 1 A 50)
first_50_iterations = sorted(df_original["Iteración"].unique())[:50]

# Filtrar el DataFrame manteniendo todas las filas y candidatos (K_Path = 1 a 5) de estas iteraciones
df_base = df_original[df_original["Iteración"].isin(first_50_iterations)].copy()

# 3. EXPORTAR EL TRÁFICO "BASE" ACTUALIZADO
df_base.to_csv("demandas_base_upgrade.csv", index=False)

print(f"--- PROCESAMIENTO EXITOSO ---")
print(f"Se extrajeron {len(first_50_iterations)} demandas base de la red (total {len(df_base)} filas/caminos candidatos).")
print(f"Archivo guardado listo para WA como: 'demandas_base_upgrade.csv'")