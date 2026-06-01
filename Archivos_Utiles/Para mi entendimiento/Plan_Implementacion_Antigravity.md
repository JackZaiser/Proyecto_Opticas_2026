# Plan de Implementación - Actualización de Modelo de Tráfico REFEFO (Grupo 1)

Este documento detalla el plan técnico para cumplir con la parte obligatoria del Proyecto Integrador 2026 para el **Grupo 1**. La solución aborda la asignación de longitudes de onda (WA/RWA) en la red REFEFO utilizando un ancho de banda fijo de **100 GHz (38 canales en total)**.

Para asegurar la portabilidad del código tanto en la PC personal como en el laboratorio de la facultad (donde no siempre se tienen permisos de administración ni recursos para instalar librerías pesadas), **eliminaremos por completo la dependencia de PyTorch y PyTorch Geometric**, reemplazándola con una implementación matemática equivalente en Python puro y NumPy.

---

## User Review Required

> [!IMPORTANT]
> **Eliminación de PyTorch y PyTorch Geometric:** Reemplazaremos estas dependencias pesadas por NumPy y estructuras de datos nativas de Python en `graph_utils_print_v2.py` y `datos generales V1.py`. Esto garantiza que los scripts se puedan ejecutar en segundos en cualquier máquina utilizando el entorno virtual provisto (`entorno`).
>
> **Definición de Tráfico Base y Extra:**
> 1. **Tráfico Base:** Se define como las primeras 50 demandas de `demandas_refefo.csv` (iteraciones 1 a 50). Generaremos `demandas_base_upgrade.csv` conteniendo estas 50 demandas con sus candidatos.
> 2. **Tráfico Extra:** Se define como la adición de 200 demandas adicionales (iteraciones 51 a 250), sumando un total de 250 demandas concurrentes en la red.

---

## Proposed Changes

### 1. Eliminación de PyTorch y Portabilidad
Modificaremos los scripts de utilidad para que no requieran `torch` ni `torch_geometric`. Implementaremos una clase `TensorMock` y `DataMock` en NumPy que emulen la interfaz utilizada por los scripts existentes.

#### [MODIFY] [graph_utils_print_v2.py](file:///home/jackzaiser/Escritorio/Proyecto_Final_Opticas/Archivos_Utiles/graph_utils_print_v2.py)
- Reemplazar los imports de `torch` y `torch_geometric` por un wrapper ligero basado en `numpy`.
- Implementar la clase `TensorMock` para emular `.t()`, `.numpy()`, `.shape`, `.item()` y el indexado de PyTorch.
- Implementar la clase `DataMock` que exponga `x`, `edge_index` y `edge_attr` de forma idéntica a `Data` de PyG.

#### [MODIFY] [datos generales V1.py](file:///home/jackzaiser/Escritorio/Proyecto_Final_Opticas/Archivos_Utiles/datos%20generales%20V1.py)
- Modificar el script para importar la nueva versión sin PyTorch de `GraphProcessor`.

---

### 2. Preparación de Datos: Generación de Tráfico Base
#### [MODIFY] [Nuevo_Trafico_Base.py](file:///home/jackzaiser/Escritorio/Proyecto_Final_Opticas/Archivos_Utiles/Nuevo_Trafico_Base.py)
- Corregir el script para que lea correctamente la estructura de `demandas_refefo.csv` (que ya contiene las velocidades actualizadas de 100G a 400G y su factibilidad física por GNPy).
- Extraer las primeras **50 demandas únicas** (iteraciones 1 a 50, incluyendo sus 5 alternativas de camino cada una, resultando en 250 filas en total) y exportarlas a `demandas_base_upgrade.csv`.

---

### 3. Implementación de Algoritmos de WA (Tráfico Base)
Crearemos un script centralizador de simulación de WA/RWA. Para el tráfico base (WA), fijaremos el camino a la **primera opción de camino físicamente factible (K_Path = 1 o el menor factible)** y asignaremos canales utilizando tres métodos:
1. **Aleatorio (Random WA):** Asigna un canal disponible al azar de entre los 38 canales de 100 GHz.
2. **First-Fit WA:** Asigna el primer canal libre (del 1 al 38) en todo el camino.
3. **MILP WA (PuLP + CBC):** Resuelve el problema de asignación de longitudes de onda optimizando el uso espectral (minimizando el canal máximo ocupado o la congestión) usando programación lineal entera.

---

### 4. Implementación de RWA (Tráfico Base + 200 Demandas Extra)
Para el escenario RWA con las 250 demandas (50 base + 200 extra):
- **Enrutamiento (R):** Para cada demanda se evalúan sus 5 caminos más cortos candidates en `demandas_refefo.csv`. Se seleccionará el camino factible óptimo en combinación con el canal espectral.
- **Asignación (WA):** Se implementan las variantes de enrutamiento y asignación conjunta para:
  - **Random RWA:** Selecciona un camino viable al azar entre los factibles y le asigna un canal libre al azar.
  - **First-Fit RWA:** Selecciona el camino factible que permita la asignación de canal de menor índice espectral disponible.
  - **MILP RWA:** Modela el problema de decisión conjunta de selección de camino (entre los 5 candidatos) y canal espectral para minimizar los bloqueos y optimizar la utilización.

---

### 5. Cálculo de Métricas de Calidad
Al finalizar cada simulación, se calcularán y guardarán en planillas los siguientes parámetros:
- **Tiempos de Ejecución:** Tiempo mínimo, máximo y promedio por demanda.
- **Probabilidad de Bloqueo:** Bloqueo individual por enlace (arista del grafo) y promedio de la red.
- **Métricas de Espectro:**
  - **Fragmentación Espectral:** Relación de bloques libres aislados.
  - **Contigüidad:** Capacidad de encontrar bloques libres contiguos.
- **Carga de la Red:** Variación entre la mínima y máxima cantidad de canales ocupados y promedio global.

Exportaremos estos datos en archivos CSV formateados (`resultado_metricas_base.csv`, `resultado_metricas_rwa.csv`) para su fácil incorporación en el informe final.

---

## Verification Plan

### Automated Tests
1. **Prueba de Compatibilidad (Sin PyTorch):** Ejecutar `graph_utils_print_v2.py` y `datos generales V1.py` en el entorno virtual `/home/jackzaiser/Escritorio/entorno/entorno/bin/python3` para verificar la ausencia de errores de importación y verificar el correcto procesamiento del grafo.
2. **Ejecución del Pipeline:** Correr la simulación completa de WA (base) y RWA (base+extra) usando los tres algoritmos y verificar que la probabilidad de bloqueo, fragmentación y distribución de carga se calculen y guarden exitosamente.
3. **Visualización y Reporte:** Imprimir una tabla comparativa clara con el desempeño (tiempos, bloqueos, fragmentación) de los métodos Aleatorio, First-Fit y MILP.
