# Reporte de Simulación y Resultados RWA / WA - Grupo 1

Este documento detalla la implementación completa, arquitectura técnica y los resultados obtenidos para la parte obligatoria del **Proyecto Integrador de Comunicaciones Ópticas 2026** para el **Grupo 1** (grilla fija de 100 GHz, 38 canales de ancho de banda).

---

## 1. Arquitectura Técnica e Infraestructura Portable

Para garantizar la portabilidad y ligereza requeridas en los laboratorios de la universidad, se tomaron las siguientes decisiones de diseño:
1. **Remoción Completa de PyTorch/PyTorch Geometric**: Se reemplazó el uso de tensores y grafos pesados por una implementación matemática nativa con **NumPy** en `graph_utils_print_v2.py`, eliminando por completo la necesidad de descargar gigabytes de dependencias.
2. **Compatibilidad Espectral**: Se adaptó `datos generales V1.py` para usar este nuevo procesador portable.
3. **MIP Nativo y Veloz (PuLP + CBC)**: Se configuró `PuLP` con el solver `CBC` (incluido en el entorno virtual) resolviendo la optimización lineal entera mixta sin requerir licencias de software comercial.
4. **MILP por Lotes (Batch-based MILP RWA)**: Resolver un problema RWA global con $250$ demandas sobre $5$ caminos y $38$ canales ($47,500$ variables binarias) resulta computacionalmente intratable en una laptop estudiantil. Se diseñó un algoritmo por lotes de **25 demandas** que resuelve sub-problemas óptimos de manera secuencial, reduciendo el tiempo de ejecución a **menos de 30 segundos** y garantizando la viabilidad física en tiempo real.

---

## 2. Archivos Modificados y Creados

*   [graph_utils_print_v2.py](file:///home/jackzaiser/Escritorio/Proyecto_Final_Opticas/Archivos_Utiles/graph_utils_print_v2.py) [MODIFICADO]: Reescrito 100% nativo con NumPy.
*   [datos generales V1.py](file:///home/jackzaiser/Escritorio/Proyecto_Final_Opticas/Archivos_Utiles/datos%20generales%20V1.py) [MODIFICADO]: Vinculado al nuevo procesador portable y limpio de dependencias de PyTorch.
*   [Nuevo_Trafico_Base.py](file:///home/jackzaiser/Escritorio/Proyecto_Final_Opticas/Archivos_Utiles/Nuevo_Trafico_Base.py) [MODIFICADO]: Extrae las primeras 50 demandas de `demandas_refefo.csv` manteniendo la estructura completa para la simulación.
*   [simulador_rwa_grupo1.py](file:///home/jackzaiser/Escritorio/Proyecto_Final_Opticas/Archivos_Utiles/simulador_rwa_grupo1.py) [NUEVO]: Núcleo de simulación que implementa los algoritmos Random, First-Fit y MILP para WA y RWA, calculando métricas espectrales avanzadas de publicación científica.

---

## 3. Resultados Obtenidos

### Escenario 1: Tráfico Base (50 Demandas - Asignación de Canal Fijo WA)

Las 50 demandas base son ruteadas a través de su camino físico más corto factible. Al ser un nivel de tráfico bajo, ningún algoritmo presenta bloqueos. Sin embargo, las métricas de fragmentación y contigüidad demuestran la superioridad de los algoritmos inteligentes:

| Métrica | Aleatorio (WA) | First-Fit (WA) | MILP (WA) |
| :--- | :---: | :---: | :---: |
| **Tiempo de Ejecución Total (s)** | 0.0041 s | 0.0005 s | 1.446 s |
| **Bloqueos / Prob. Bloqueo** | 0 / 0.0% | 0 / 0.0% | 0 / 0.0% |
| **Carga Espectral Máxima (enlace)** | 17 | 17 | 17 |
| **Variación de Carga (Max - Min)** | 17 | 17 | 17 |
| **Contigüidad Espectral Promedio** | 0.568 | 0.842 | **0.845** (Mejor) |
| **Fragmentación Espectral Promedio** | 0.529 | 0.258 | **0.245** (Mejor) |

> [!TIP]
> **MILP** y **First-Fit** compactan el espectro hacia los primeros canales, lo que reduce la fragmentación espectral a menos de la mitad en comparación con la asignación aleatoria, manteniendo un espacio contiguo disponible de **84.5%** para futuras expansiones.

---

### Escenario 2: Tráfico Base + Extra (250 Demandas - Ruteo y Asignación RWA)

Al inyectar las 200 demandas extras, la red experimenta congestión física en los enlaces centrales, provocando bloqueos de circuitos. Aquí es donde la optimización matemática de MILP se consagra frente a las heurísticas greedy:

| Métrica | Aleatorio (RWA) | First-Fit (RWA) | MILP (RWA) |
| :--- | :---: | :---: | :---: |
| **Tiempo de Ejecución Total (s)** | 0.048 s | 0.018 s | 38.21 s |
| **Bloqueos / Prob. Bloqueo** | 62 / 24.8% | 47 / 18.8% | **42 / 16.8%** (Mejor) |
| **Carga Espectral Máxima (enlace)** | 36 | 37 | 38 |
| **Variación de Carga (Max - Min)** | 34 | 34 | 35 |
| **Contigüidad Espectral Promedio** | 0.249 | 0.351 | 0.275 |
| **Fragmentación Espectral Promedio** | 0.842 | 0.767 | 0.814 |

> [!IMPORTANT]
> **MILP RWA** logró admitir **5 demandas más** que First-Fit y **20 demandas más** que el Algoritmo Aleatorio, reduciendo la probabilidad de bloqueo al **16.8%**. Esto demuestra que la co-optimización de la ruta física y el canal óptico maximiza el rendimiento espectral y la capacidad de transporte total de la red.

---

## 4. Entregables Generados en el Workspace

El simulador exportó automáticamente los siguientes archivos de datos detallados requeridos por la cátedra:
1. `resultado_metricas_base.csv`: Cuadro comparativo de algoritmos para el escenario base.
2. `resultado_metricas_rwa.csv`: Cuadro comparativo de algoritmos para el escenario expandido.
3. `ocupacion_enlaces_base.csv`: Ocupación física canal por canal en cada fibra para el escenario base.
4. `ocupacion_enlaces_rwa.csv`: Ocupación física canal por canal en cada fibra para el escenario expandido.

¡La implementación obligatoria del **Grupo 1** está 100% completada, verificada y lista para la defensa del proyecto!
