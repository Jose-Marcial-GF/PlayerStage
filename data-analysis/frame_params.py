"""Comparación de métricas para distintos valores de los parámetros.

Uso: python frame_params.py <algoritmo> <logs> <parametros.csv> <objetivos.csv> <carpeta_salida>
"""

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from metrics import compute_metrics
from plotting.common import ALGORITHMS, METRICS, NEAR_GOAL, load_goals

# Claves de agrupación de las pruebas (tabla resumen)
SUMMARY_KEYS = ["mapa", "parametro", "fila", "valor", "sensor", "ruido"]

# Características del formato a utilizar para guardar el CSV de salida
CSV_FORMAT = {"index": False, "sep": ";", "decimal": ",", "encoding": "utf-8-sig"}

# Métricas válidas aunque el robot no llegue al objetivo
VALID_IF_NOT_ARRIVED = ["final_goal_distance", "stops", "stall_collisions"]

# Métricas no promediadas entre mapas (dependen de la geometría del mapa)
PER_MAP = ["time", "path_length"]

# Fila del CSV (regex sobre el nombre)
ROW = re.compile(r"_f(\d+)_\d+_")


def main():
    if len(sys.argv) != 6 or sys.argv[1] not in ALGORITHMS:
        sys.exit(__doc__)
    algorithm = sys.argv[1]
    logs, params, goals, output = map(Path, sys.argv[2:])

    # Una fila por prueba
    runs = collect_runs(algorithm, logs, read_configs(params), load_goals(goals))

    # Guardar tablas con la información de las pruebas (completa + resumida + global) 
    output.mkdir(parents=True, exist_ok=True)
    (output / f"summary_{algorithm}.csv").write_text(report_tables(runs), encoding="utf-8-sig")
    (output / f"global_{algorithm}.csv").write_text(global_tables(runs), encoding="utf-8-sig")
    runs.to_csv(output / f"runs_{algorithm}.csv", **CSV_FORMAT)
    print(f"{len(runs)} pruebas totales. Tablas guardadas en {output.resolve()}")


def read_configs(path):
    # Leer la configuración de cada fila del CSV
    table = pd.read_csv(path, dtype=str)
    return {number: describe_config(row) for number, row in enumerate(table.to_dict("records"), start=1)}


def describe_config(row):
    # Parámetros modificados por una fila
    changed = {name.removesuffix("_0ms").removesuffix("_1ms"): value
               for name, value in row.items() if value != "-1" and name != "max_speed"}
    if changed:
        # max_speed solo se nombra si cambia junto con otros parámetros
        if row.get("max_speed", "-1") != "-1":
            changed["max_speed"] = row["max_speed"]
        return "/".join(changed), "/".join(changed.values()).replace(".", ",")

    return "max_speed", "defecto" if row["max_speed"] == "-1" else row["max_speed"].replace(".", ",")


def collect_runs(algorithm, folder, configs, goals):
    # Métricas individuales de cada prueba
    groups = {}
    for path in sorted(folder.rglob(f"*_{algorithm}_*.log"), key=lambda path: path.stem.split("_")[-6:]):
        parts = path.stem.split("_")
        groups.setdefault((parts[0], parts[2], "noise" in parts), []).append(path)
    if not groups:
        sys.exit(f"No hay logs de {algorithm} en {folder}")

    runs = []
    for (map_name, sensor, noise), paths in groups.items():
        for path in paths:
            # Obtener la configuración de la prueba
            number = int(ROW.search(path.name)[1])
            parameter, value = configs[number]

            # Calcular las métricas
            metrics = compute_metrics(path, goals[map_name]) or dict.fromkeys(METRICS, np.nan)
            runs.append({"parametro": parameter, "fila": number, "valor": value, "sensor": sensor,
                         "ruido": noise, "mapa": map_name, "log": path.name,
                         "llega_objetivo": metrics["final_goal_distance"] <= NEAR_GOAL,
                         **{name: metrics[name] for name in METRICS}})

    return pd.DataFrame(runs)


def summarize(runs):
    # Obtener métricas resumidas en base a las pruebas individuales
    data = runs.copy()
    only_arrived = [name for name in METRICS if name not in VALID_IF_NOT_ARRIVED]
    data[only_arrived] = data[only_arrived].where(data["llega_objetivo"], axis=0)

    # Datos agrupados de las pruebas (media y desviación estándar)
    groups = data.groupby(SUMMARY_KEYS)
    summary = groups.agg(n=("llega_objetivo", "size"), llegadas=("llega_objetivo", "mean"),
                         **{name: (name, "mean") for name in METRICS})
    return summary.join(groups[list(METRICS)].std(ddof=0).add_suffix("_std")).reset_index()


def report_tables(runs):
    # Crea tablas formateadas en CSV con las métricas resumidas de cada prueba
    summary = summarize(runs)
    tables = []
    for (map_name, sensor, noise, parameter), group in summary.groupby(["mapa", "sensor", "ruido", "parametro"]):
        title = f"{map_name} - {sensor}{' - con ruido' if noise else ''} - {parameter}"
        tables.append(f"{title}\n{format_table(group)}")
    return "\n".join(tables)


def global_tables(runs):
    # Tablas globales (tiempo/longitud por mapa, media para todos los mapas)
    summary = summarize(runs)
    tables = map_tables(summary)

    # Añadir una tabla por parámetro
    for (sensor, noise, parameter), group in summary.groupby(["sensor", "ruido", "parametro"]):
        title = f"global - {sensor}{' - con ruido' if noise else ''} - {parameter}"
        tables.append(parameter_table(title, group))

    return "\n".join(tables)


def parameter_table(title, group):
    # Filtrar mapas por llegadas al objetivo
    lowest_arrivals = group.groupby("mapa")["llegadas"].min()
    fair_maps = lowest_arrivals[lowest_arrivals > 0].index
    fair_group = group[group["mapa"].isin(fair_maps)]

    # Llegadas, distancia, paradas y colisiones: media de todos los mapas
    general = group.groupby(["fila", "valor"])[["llegadas", *VALID_IF_NOT_ARRIVED]].mean()

    # Suavidad y giros: media solo de los mapas que han llegado al objetivo
    driving_names = [name for name in METRICS if name not in VALID_IF_NOT_ARRIVED + PER_MAP]
    driving = fair_group.groupby(["fila", "valor"])[driving_names].mean()

    # Juntar ambas partes
    means = general.join(driving)
    cells = means.map(lambda value: "-" if pd.isna(value) else format_number(value))

    title += f" (mapas comparados: {len(fair_maps)} de {group['mapa'].nunique()})"
    return f"{title}\n{to_csv_table(cells, means.index.get_level_values('valor'))}"


def map_tables(summary):
    # Construir las tablas de tiempo total y longitud (Configuraciones = filas, mapas = columnas)
    tables = []
    for (sensor, noise), group in summary.groupby(["sensor", "ruido"]):
        for name in PER_MAP:
            cells = group.assign(celda=format_cells(group, name))
            table = cells.pivot(index=["parametro", "fila", "valor"], columns="mapa", values="celda")
            title = f"{METRICS[name]} por mapa - {sensor}{' - con ruido' if noise else ''}"
            text = table.droplevel("fila").to_csv(sep=";", index_label=["Parámetro", "Valor"], lineterminator="\n")
            tables.append(f"{title}\n{text}")
    return tables


def format_table(group):
    # Añadir celdas de número de pruebas y llegadas al objetivo
    cells = pd.DataFrame({"n": group["n"].astype(str), "llegadas": group["llegadas"].map(format_number)})

    # Añadir celdas de las métricas (media +- desviación típica)
    for name in METRICS:
        cells[name] = format_cells(group, name)

    return to_csv_table(cells, group["valor"])


def format_cells(group, name):
    # "media +- desviación" de una métrica
    return ["-" if pd.isna(mean) else f"{format_number(mean)} ± {format_number(std)}"
            for mean, std in zip(group[name], group[f"{name}_std"])]


def to_csv_table(cells, values):
    # Ordenar datos en las filas y columnas
    table = cells.set_index(values).T
    table = table.rename(index={"n": "Ensayos", "llegadas": "Proporción de llegadas al objetivo", **METRICS})
    return table.to_csv(sep=";", index_label="Métrica", lineterminator="\n")


def format_number(value):
    return f"{value:.2f}".replace(".", ",")


if __name__ == "__main__":
    main()
