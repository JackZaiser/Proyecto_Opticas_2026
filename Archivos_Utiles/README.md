# Simulador de Redes Ópticas RWA / WA - Grupo 1 (100 GHz)

Este repositorio contiene la solución completa de la parte obligatoria del **Proyecto Integrador de Comunicaciones Ópticas 2026** para el **Grupo 1** (Grilla fija de 100 GHz, con 38 canales en total).

## 🚀 Requisitos e Instalación

Gracias a la refactorización portable realizada, **no necesitás descargar ni configurar librerías pesadas como PyTorch o PyTorch Geometric**. El código corre nativamente de forma ultra liviana.

Para instalar las dependencias requeridas (NumPy, Pandas y PuLP), simplemente abrí una terminal en este directorio y ejecutá:
```bash
pip install -r requirements.txt
```

---

## 📂 Guía de Ejecución (Orden de los Scripts)

Para regenerar todos los datos, configuraciones y simulaciones desde cero, debés ejecutar los archivos en el siguiente orden secuencial:

### 1️⃣ Generar el Tráfico Base Coherente
```bash
python "Nuevo_Trafico_Base.py"
```
* **Qué hace**: Toma las demandas históricas de `demandas_refefo.csv` y extrae las primeras 50 demandas únicas de la red (Iteraciones 1 a 50) para formar el tráfico inicial libre de bloqueos.
* **Resultado**: Crea `demandas_base_upgrade.csv`.

### 2️⃣ Generar Variables de Configuración de la Red
```bash
python "datos generales V1.py"
```
* **Qué hace**: Procesa la topología de la red (`network.json`) y las especificaciones de transceptores (`equipment.json`) de forma matemática pura.
* **Resultado**: Exporta e imprime `datos_generales.csv` con las constantes globales de espectro y grillas (como el total de 304 sub-slots de 12.5 GHz y las capacidades 100G-400G).

### 3️⃣ Correr el Simulador Óptico Principal
```bash
python "simulador_rwa_grupo1.py"
```
* **Qué hace**: Ejecuta las simulaciones comparativas para los algoritmos **Aleatorio**, **First-Fit** y **MILP (PuLP/CBC)** bajo dos escenarios:
  * **WA (Tráfico Base - 50 demandas)**: Asignación espectral sobre caminos fijos.
  * **RWA (Base + Extra - 250 demandas)**: Ruteo dinámico y asignación sobre los 5 caminos físicos más cortos de la red.
* **Resultado**: Exporta las métricas de rendimiento y planos de ocupación física canal por canal:
  * `resultado_metricas_base.csv` & `resultado_metricas_rwa.csv` (Comparaciones de performance).
  * `ocupacion_enlaces_base.csv` & `ocupacion_enlaces_rwa.csv` (Ocupación espectral detallada por enlace).

---

## 📊 Métricas Espectrales Avanzadas Calculadas
* **Probabilidad de Bloqueo ($P_b$)**: Relación entre circuitos denegados y totales, tanto global como ponderado por enlace.
* **Contigüidad Espectral**: Medida de continuidad física en el espectro para admitir futuros tráficos sin reordenamiento.
* **Fragmentación Espectral**: Índice de dispersión del espectro libre basado en tamaños de bloques contiguos elevados al cuadrado (estándar de publicaciones IEEE).
