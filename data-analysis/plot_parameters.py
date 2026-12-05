"""Comparar configuraciones de VFH y ND usando report.json y los CSV de pruebas.

Uso: python plot_parameters.py [--maps mapa2] [--metrics time path_length]
No lee los logs: asigna configuraciones por el instante incluido en sus nombres.
Requiere los mismos CSV y el mismo orden usados durante los experimentos.
Salida predeterminada: outputs/parameters, relativa a este script.
"""

import csv
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, PercentFormatter

from ploting_logs import (ALGORITHMS, SENSORS, SENSOR_LABELS, METRICS,
                         METRIC_CRITERIA, HelpParser)


FAMILIES = {
    "vfh": {
        "cutoffs": ("Umbrales conjuntos", ("free_space_cutoff_0ms", "free_space_cutoff_1ms", "obs_cutoff_0ms", "obs_cutoff_1ms"), "free_space_cutoff_0ms", "Umbral conjunto (millones)", 1e6),
        "safety_dist": ("Distancia de seguridad", ("safety_dist_0ms", "safety_dist_1ms"), "safety_dist_0ms", "Distancia de seguridad (m)", 1),
        "direction_weights": ("Pesos de dirección", ("weight_desired_dir", "weight_current_dir"), "weight_current_dir", "Peso de mantener el rumbo (objetivo fijo)", 1),
        "sector_angle": ("Resolución angular", ("sector_angle",), "sector_angle", "Ángulo del sector (grados)", 1),
        "max_speed": ("Velocidad máxima", ("max_speed",), "max_speed", "Velocidad máxima (m/s)", 1)},
    "nd": {
        "avoid_dist": ("Distancia de evitación", ("avoid_dist",), "avoid_dist", "Distancia de evitación (m)", 1),
        "safety_dist": ("Margen de seguridad", ("safety_dist",), "safety_dist", "Margen de seguridad (m)", 1),
        "laser_buffer": ("Memoria del láser", ("laser_buffer",), "laser_buffer", "Barridos de láser almacenados", 1),
        "max_speed": ("Velocidad máxima", ("max_speed",), "max_speed", "Velocidad máxima (m/s)", 1)}}
EFFICIENCY = {"time", "path_length"}
ARRIVAL = "arrivals"
LOG_NAME = re.compile(r"^(?P<map>.+)_(?P<algorithm>vfh|nd)_(?P<sensor>laser|sonar)_(?P<iteration>\d+)_+(?:(?P<noise>noise)_*)?(?P<date>\d{4}(?:_\d{2}){5})$")


def load_configurations(path, algorithm):
    # Cada fila de datos del CSV recibe un ID estable dentro de ese fichero
    configurations = []
    with open(path, encoding="utf-8-sig", newline="") as file:
        for index, row in enumerate(csv.DictReader(file), 1):
            if not any(value and value.strip() for value in row.values()):
                continue
            parameters = {key: float(value) for key, value in row.items()}
            if not all(np.isfinite(value) for value in parameters.values()):
                raise ValueError(f"{path}: configuración {index} con valores no finitos")
            overrides = {key: value for key, value in parameters.items() if value != -1}
            changed = set(overrides) - {"max_speed"}
            if not changed:
                family = "max_speed" if "max_speed" in overrides else "baseline"
            else:
                candidates = [key for key, (_, fields, _, _, _) in FAMILIES[algorithm].items()
                              if changed <= set(fields)]
                if len(candidates) != 1:
                    raise ValueError(f"{path}: fila {index} cambia varias familias o parámetros no reconocidos")
                family = candidates[0]
            configurations.append({"id": f"P{len(configurations) + 1:02d}", "csv_row": index,
                                   "family": family, "parameters": parameters, "overrides": overrides})
    if not configurations:
        raise ValueError(f"CSV sin configuraciones: {path}")
    return configurations


def assign_configurations(report, configurations, repetitions=5):
    # Incluir los omitidos para que no se desplacen las filas de los siguientes ensayos
    groups, seen = defaultdict(list), set()
    entries = [(row, False) for row in report["results"]] + [(row, True) for row in report.get("skipped", [])]
    for row, skipped in entries:
        name = str(row["log"]).replace("\\", "/").rsplit("/", 1)[-1]
        match = LOG_NAME.fullmatch(Path(name).stem)
        if match is None or name in seen:
            raise ValueError(f"Nombre no reconocido o repetido en el informe: {name}")
        seen.add(name)
        info = match.groupdict()
        stamp = datetime.strptime(info["date"], "%Y_%m_%d_%H_%M_%S")
        for key in ("map", "algorithm", "sensor"):
            if key in row and row[key] != info[key]:
                raise ValueError(f"Metadatos incompatibles con el nombre: {name}")
        if "iteration" in row and row["iteration"] != int(info["iteration"]):
            raise ValueError(f"Repetición incompatible con el nombre: {name}")
        condition = "noise" if info["noise"] else "clean"
        key = (condition, info["algorithm"], info["sensor"], info["map"])
        groups[key].append({**row, "log": name, "map": info["map"], "algorithm": info["algorithm"],
                            "sensor": info["sensor"], "iteration": int(info["iteration"]),
                            "condition": condition, "timestamp": stamp.isoformat(), "skipped": skipped})
    assigned = []
    for (condition, algorithm, sensor, map_name), rows in sorted(groups.items()):
        rows.sort(key=lambda row: row["timestamp"])
        expected = len(configurations[algorithm]) * repetitions
        if len(rows) != expected:
            raise ValueError(f"{algorithm}/{sensor}/{map_name}/{condition}: {len(rows)} registros; se esperaban {expected}. No se puede inferir el CSV con seguridad")
        for index, configuration in enumerate(configurations[algorithm]):
            block = rows[index * repetitions:(index + 1) * repetitions]
            if [row["iteration"] for row in block] != list(range(1, repetitions + 1)):
                raise ValueError(f"{algorithm}/{sensor}/{map_name}/{configuration['id']}: bloque de repeticiones incompleto o desordenado")
            for row in block:
                row["configuration"] = configuration["id"]
                assigned.append(row)
    # La secuencia de configuraciones también debe concordar entre los mapas
    timelines = defaultdict(lambda: defaultdict(list))
    for row in assigned:
        timelines[(row["condition"], row["algorithm"], row["sensor"])][row["configuration"]].append(row["timestamp"])
    for key, periods in timelines.items():
        last = None
        for configuration in configurations[key[1]]:
            times = periods[configuration["id"]]
            if last is not None and min(times) <= last:
                raise ValueError(f"{key}: el orden de configuraciones entre mapas no concuerda con el lanzador")
            last = max(times)
    for algorithm, maps in report["algorithms"].items():
        for map_name, summary in maps.items():
            actual = sum(row["algorithm"] == algorithm and row["map"] == map_name for row in assigned)
            if actual != summary["logs"]:
                raise ValueError(f"{algorithm}/{map_name}: faltan registros respecto al resumen del informe")
    return assigned, len(groups)


def finite(value):
    return value is not None and isinstance(value, (int, float)) and np.isfinite(value)


def summarize(trials, threshold):
    # Distinguir falta de métricas, falta de llegadas y un valor realmente cero
    measured = [row for row in trials if not row["skipped"]]
    valid = [row for row in measured if finite(row.get("final_goal_distance"))]
    near = [row for row in valid if row["final_goal_distance"] <= threshold]
    metrics = {}
    for metric in METRICS:
        source = near if metric in EFFICIENCY else measured
        values = [float(row[metric]) for row in source if finite(row.get(metric))]
        metrics[metric] = {"count": len(values), "values": values,
                           "mean": float(np.mean(values)) if values else None,
                           "std": float(np.std(values)) if values else None}
    return {"attempts": len(trials), "with_metrics": len(measured), "goal_valid": len(valid),
            "arrivals": len(near), "arrival_rate": len(near) / len(valid) if valid else None,
            "metrics": metrics}


def build_summaries(assigned, threshold):
    groups = defaultdict(list)
    for row in assigned:
        key = (row["condition"], row["algorithm"], row["sensor"], row["map"], row["configuration"])
        groups[key].append(row)
    return {key: summarize(rows, threshold) for key, rows in groups.items()}


def sweep_configurations(configurations, algorithm, family):
    # Verificar que el barrido cambia solo el parámetro o grupo indicado
    _, fields, axis, _, scale = FAMILIES[algorithm][family]
    rows = [row for row in configurations if row["family"] == family]
    if not rows:
        return []
    varying = set(fields) if family in ("cutoffs", "safety_dist") else {axis}
    fixed = [{key: value for key, value in row["overrides"].items() if key not in varying} for row in rows]
    if any(value != fixed[0] for value in fixed[1:]):
        raise ValueError(f"{algorithm}/{family}: también cambian parámetros que deberían permanecer fijos")
    values = []
    for row in rows:
        if axis not in row["overrides"]:
            raise ValueError(f"{algorithm}/{family}: no se especifica el parámetro del eje X")
        value = row["overrides"][axis]
        if len(varying) > 1 and any(row["overrides"].get(field) != value for field in varying):
            raise ValueError(f"{algorithm}/{family}: los parámetros conjuntos no tienen el mismo valor")
        values.append(value)
    if len(set(values)) != len(values):
        raise ValueError(f"{algorithm}/{family}: hay valores duplicados en el barrido")
    return sorted(rows, key=lambda row: row["overrides"][axis] / scale)


def configuration_label(configuration, sensor=None):
    family, values = configuration["family"], configuration["overrides"]
    if family == "baseline":
        description = "predeterminados"
    elif family == "cutoffs":
        description = f"umbrales={values['free_space_cutoff_0ms'] / 1e6:g} millones"
    elif family == "direction_weights":
        description = f"pesos objetivo/rumbo={values['weight_desired_dir']:g}/{values['weight_current_dir']:g}"
    elif family == "safety_dist" and "safety_dist_0ms" in values:
        description = f"seguridad={values['safety_dist_0ms']:g} m"
    else:
        description = "; ".join(f"{key}={value:g}" for key, value in values.items() if key != "max_speed")
    if "max_speed" in values:
        description = (description + "; " if description else "") + f"vmax={values['max_speed']:g} m/s"
    if sensor == "sonar" and family == "laser_buffer":
        description += " (búfer no aplicado a sonar)"
    return f"{configuration['id']}: {description}"


def reference_configuration(configurations):
    candidates = [row for row in configurations if row["overrides"] == {"max_speed": 0.2}]
    return candidates[0] if len(candidates) == 1 else None


def metric_value(summary, metric):
    return summary["arrival_rate"] if metric == ARRIVAL else summary["metrics"][metric]["mean"]


def metric_label(metric):
    if metric == ARRIVAL:
        return "Llegadas al objetivo (%)"
    return METRICS[metric] + (" · solo llegadas" if metric in EFFICIENCY else "")


def plot_sensitivity(summaries, configurations, condition, algorithm, sensor, maps, family, metric, threshold):
    sweep = sweep_configurations(configurations, algorithm, family)
    title, _, axis, axis_label, scale = FAMILIES[algorithm][family]
    xs = np.array([row["overrides"][axis] / scale for row in sweep])
    columns = min(2, len(maps))
    rows = (len(maps) + columns - 1) // columns
    fig, axes = plt.subplots(rows, columns, figsize=(7 * columns, 3.8 * rows + 1.4), squeeze=False)
    reference = reference_configuration(configurations)
    for ax, name in zip(axes.flat, maps):
        data = [summaries[(condition, algorithm, sensor, name, row["id"])] for row in sweep]
        if metric == ARRIVAL:
            values = [100 * value["arrival_rate"] if value["arrival_rate"] is not None else np.nan for value in data]
            ax.bar(xs, values, width=min(np.diff(xs)) * 0.55 if len(xs) > 1 else 0.1, color="#2878B5", alpha=0.85)
            ax.set_ylim(0, 115)
            for x, summary in zip(xs, data):
                text = f"{summary['arrivals']}/{summary['goal_valid']}" if summary["goal_valid"] else "sin datos"
                ax.text(x, 103, text, ha="center", fontsize=9)
            if not any(value["goal_valid"] for value in data):
                ax.set_facecolor("#F3F4F6")
                ax.text(0.5, 0.5, "Sin distancias finales válidas", ha="center", transform=ax.transAxes)
        else:
            means = [value["metrics"][metric]["mean"] if value["metrics"][metric]["count"] else np.nan for value in data]
            stds = [value["metrics"][metric]["std"] or 0 for value in data]
            for x, summary in zip(xs, data):
                values = summary["metrics"][metric]["values"]
                ax.scatter(np.full(len(values), x), values, s=22, alpha=0.5, color="#2878B5", zorder=3)
                label = f"n={len(values)}; lleg. {summary['arrivals']}/{summary['goal_valid']}" if summary["goal_valid"] else "sin métricas"
                ax.text(x, 0.98, label, ha="center", va="top", fontsize=8, transform=ax.get_xaxis_transform())
            ax.errorbar(xs, means, yerr=stds, fmt="o-", color="#1F2937", capsize=4, linewidth=1.2, markersize=4, zorder=4)
            ax.margins(y=0.22, x=0.12)
            ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
            if not any(value["metrics"][metric]["count"] for value in data):
                ax.set_ylim(0, 1)
                ax.set_yticks([])
                ax.set_facecolor("#F3F4F6")
                message = "Sin llegadas" if metric in EFFICIENCY and any(value["goal_valid"] for value in data) else "Sin datos de la métrica"
                ax.text(0.5, 0.5, message, ha="center", transform=ax.transAxes)
        if reference is not None:
            value = metric_value(summaries[(condition, algorithm, sensor, name, reference["id"])], metric)
            if value is not None:
                ax.axhline(value * 100 if metric == ARRIVAL else value, color="#777777", linestyle="--", linewidth=1)
        ax.set(title=name, xlabel=axis_label, ylabel=metric_label(metric))
        ax.set_xticks(xs, [f"{x:g}\n{row['id']}" for x, row in zip(xs, sweep)])
        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)
    for ax in list(axes.flat)[len(maps):]:
        ax.set_visible(False)
    fixed = {key: value for key, value in sweep[0]["overrides"].items()
             if key not in FAMILIES[algorithm][family][1]}
    fixed_text = "; ".join(f"{key}={value:g}" for key, value in fixed.items()) or "resto predeterminado"
    if family == "direction_weights":
        fixed_text += f"; weight_desired_dir={sweep[0]['overrides']['weight_desired_dir']:g}"
    sensor_name = SENSOR_LABELS[SENSORS.index(sensor)]
    fig.suptitle(f"{algorithm.upper()} · {sensor_name} · {title} · {condition}\n{metric_label(metric)}\nFijos: {fixed_text}; llegada ≤ {threshold:g} m", fontsize=12)
    handles = [Line2D([], [], marker="o", color="#2878B5", linestyle="none", label="Ensayos individuales"),
               Line2D([], [], marker="o", color="#1F2937", label="Media ± DE poblacional")]
    if metric == ARRIVAL:
        handles = [Line2D([], [], color="#2878B5", linewidth=8, label="Proporción entre ensayos con distancia válida")]
    if reference is not None:
        handles.append(Line2D([], [], color="#777777", linestyle="--", label=f"Referencia {reference['id']} (vmax=0.2 m/s)"))
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.01), ncol=min(3, len(handles)), fontsize=9)
    fig.tight_layout(rect=(0, 0.075, 1, 1))
    return fig


def color_limits(summaries, metric):
    if metric == ARRIVAL or metric.startswith("smoothness_"):
        return (0, 1)
    values = [metric_value(value, metric) for value in summaries.values() if metric_value(value, metric) is not None]
    return (0, max(values) if values and max(values) > 0 else 1)


def plot_heatmap(summaries, configurations, condition, algorithm, sensor, maps, metric, limits, threshold):
    matrix = np.array([[metric_value(summaries[(condition, algorithm, sensor, name, row["id"])], metric)
                        for name in maps] for row in configurations], dtype=float)
    preference = "max" if metric == ARRIVAL else METRIC_CRITERIA[metric][0]
    cmap = plt.get_cmap("RdYlGn" if preference == "max" else "RdYlGn_r").copy()
    cmap.set_bad("#D9DDE2")
    norm = Normalize(*limits)
    fig, ax = plt.subplots(figsize=(max(11, 6 + len(maps)), max(5, 0.36 * len(configurations) + 2.3)))
    image = ax.imshow(np.ma.masked_invalid(matrix), cmap=cmap, norm=norm, aspect="auto")
    ax.set_xticks(range(len(maps)), maps)
    ax.set_yticks(range(len(configurations)), [configuration_label(row, sensor) for row in configurations], fontsize=8)
    reference = reference_configuration(configurations)
    if reference:
        ax.get_yticklabels()[configurations.index(reference)].set_fontweight("bold")
    for i, configuration in enumerate(configurations):
        for j, name in enumerate(maps):
            summary = summaries[(condition, algorithm, sensor, name, configuration["id"])]
            value = matrix[i, j]
            if not np.isfinite(value):
                text, color = "—", "#333333"
            else:
                rgba = cmap(norm(value))
                color = "white" if np.dot(rgba[:3], [0.2126, 0.7152, 0.0722]) < 0.45 else "#17212B"
                if metric == ARRIVAL:
                    text = f"{summary['arrivals']}/{summary['goal_valid']}"
                    if summary["goal_valid"] < summary["attempts"]:
                        text += "*"
                else:
                    precision = 3 if metric.startswith("smoothness_") else 2
                    text = f"{value:.{precision}f}\nn={summary['metrics'][metric]['count']}"
            ax.text(j, i, text, ha="center", va="center", fontsize=8, color=color)
    colorbar = fig.colorbar(image, ax=ax, pad=0.025, fraction=0.045)
    colorbar.set_label("Llegadas (%)" if metric == ARRIVAL else METRICS[metric] + " · media")
    if metric == ARRIVAL:
        colorbar.ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.set_title(f"{algorithm.upper()} · {SENSOR_LABELS[SENSORS.index(sensor)]} · {condition}\n{metric_label(metric)} · llegada ≤ {threshold:g} m", fontsize=12, pad=12)
    ax.set_xlabel("Mapa")
    fig.text(0.5, 0.015, "Verde: valor preferible; rojo: menos preferible; gris: sin observaciones.\nInterpretar siempre junto a las llegadas; Pxx corresponde a la fila de datos del CSV.", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.065, 1, 1))
    return fig


def fmt(value, precision=2):
    return "—" if value is None else f"{value:.{precision}f}".replace(".", ",")


def write_tables(folder, configurations, summaries, images, threshold, repetitions):
    lines = ["# Comparación de parámetros de VFH y ND", "",
             f"Llegada: distancia final ≤ {fmt(threshold)} m. Repeticiones esperadas por configuración: {repetitions}.",
             "La asignación se infiere del orden temporal de los nombres: requiere los mismos CSV y orden utilizados en las pruebas.",
             "Se han comprobado tamaños, iteraciones y orden de configuraciones entre mapas, incluyendo los logs omitidos del informe.",
             "Pxx identifica una fila de datos del CSV, sin contar la cabecera. Los valores -1 no sobrescriben los predeterminados del driver.",
             "Las configuraciones pueden ser equivalentes a otras que usan valores predeterminados; no se agrupan automáticamente.", "",
             "Tiempo y longitud: solo ensayos que llegan. Las demás métricas: todos los ensayos con valores válidos.",
             "No se atribuye un efecto individual cuando se cambian conjuntamente varios umbrales o márgenes.",
             "laser_buffer no se aplica a sonar: no se genera su gráfico de sensibilidad para ese sensor.",
             "La proporción de llegadas usa distancias válidas; sin datos no se convierte en cero. * indica observaciones faltantes.", ""]
    for algorithm, rows in configurations.items():
        reference = reference_configuration(rows)
        lines.extend([f"## Configuraciones {algorithm.upper()}", "",
                      f"Referencia a 0,2 m/s: {reference['id'] if reference else 'no disponible'}.", "",
                      "| ID | Familia | Sobrescrituras exactas |", "|---|---|---|"])
        for row in rows:
            overrides = "; ".join(f"{key}={value:g}" for key, value in row["overrides"].items()) or "Ninguna: predeterminados"
            lines.append(f"| {row['id']} | {row['family']} | {overrides} |")
        lines.append("")
    contexts = sorted({key[:4] for key in summaries})
    for condition, algorithm, sensor, name in contexts:
        lines.extend([f"## {algorithm.upper()} · {sensor} · {name} · {condition}", "",
                      "Distancia: todos los ensayos. Tiempo y longitud: media ± DE de las llegadas.", "",
                      "| Configuración | Familia | Con métricas | Llegadas | Distancia final media (m) | Tiempo (s) | Longitud (m) |",
                      "|---|---|---:|---:|---:|---:|---:|"])
        for configuration in configurations[algorithm]:
            value = summaries[(condition, algorithm, sensor, name, configuration["id"])]
            arrivals = f"{value['arrivals']}/{value['goal_valid']} ({fmt(100 * value['arrival_rate'], 1)} %)" if value["arrival_rate"] is not None else "Sin datos"
            distance = value["metrics"]["final_goal_distance"]["mean"]
            time = value["metrics"]["time"]
            length = value["metrics"]["path_length"]
            time_text = f"{fmt(time['mean'])} ± {fmt(time['std'])}" if time["count"] else "—"
            path_text = f"{fmt(length['mean'])} ± {fmt(length['std'])}" if length["count"] else "—"
            lines.append(f"| {configuration['id']} | {configuration['family']} | {value['with_metrics']}/{value['attempts']} | {arrivals} | {fmt(distance)} | {time_text} | {path_text} |")
        lines.append("")
    lines.extend(["## Gráficas", "", "Las curvas muestran puntos individuales, media y DE, sin desplazar aleatoriamente los valores del eje X.",
                  "La línea discontinua es la configuración de referencia a 0,2 m/s, cuando tiene valores disponibles.",
                  "Los paneles tienen escalas verticales propias por mapa; los mapas de calor comparten escala entre algoritmos y sensores para cada métrica.",
                  "Cada celda de métrica muestra su media y n; las de llegada muestran cercanos / distancias válidas.", ""])
    for image in images:
        lines.append(f"- [{image}]({image})")
    (folder / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    here = Path(__file__).resolve().parent
    client = here.parent / "playerstage-docker/client"
    parser = HelpParser(prog=f"python {Path(__file__).name}", description=__doc__, allow_abbrev=False)
    parser.add_argument("--report", type=Path, default=here / "plots/report.json", help="Informe de métricas ya calculadas")
    parser.add_argument("--vfh-csv", type=Path, default=client / "vfh.csv", help="CSV de las configuraciones VFH usadas")
    parser.add_argument("--nd-csv", type=Path, default=client / "nd_tests.csv", help="CSV de las configuraciones ND usadas")
    parser.add_argument("--output", type=Path, default=here / "outputs/parameters", help="Salida de PNG, tablas Markdown y asignación JSON")
    parser.add_argument("--algorithms", nargs="+", choices=ALGORITHMS, default=ALGORITHMS)
    parser.add_argument("--sensors", nargs="+", choices=SENSORS, default=SENSORS)
    parser.add_argument("--maps", nargs="+", help="Mapas a mostrar; por defecto, todos")
    parser.add_argument("--metrics", nargs="+", choices=list(METRICS), default=list(METRICS))
    parser.add_argument("--families", nargs="+", choices=sorted({key for families in FAMILIES.values() for key in families}), help="Familias de parámetros a mostrar")
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args()
    if args.repetitions < 1 or not np.isfinite(args.threshold) or args.threshold < 0:
        parser.error("Las repeticiones deben ser positivas y el umbral finito y no negativo")
    try:
        paths = {"vfh": args.vfh_csv, "nd": args.nd_csv}
        configurations = {algorithm: load_configurations(path, algorithm) for algorithm, path in paths.items()}
        report = json.loads(args.report.read_text(encoding="utf-8-sig"))
        assigned, series = assign_configurations(report, configurations, args.repetitions)
        for algorithm, rows in configurations.items():
            for family in FAMILIES[algorithm]:
                sweep_configurations(rows, algorithm, family)
        algorithms = list(dict.fromkeys(args.algorithms))
        sensors = list(dict.fromkeys(args.sensors))
        metrics = list(dict.fromkeys(args.metrics))
        available = {row["map"] for row in assigned if row["algorithm"] in algorithms and row["sensor"] in sensors}
        maps = sorted(set(args.maps) if args.maps else available)
        if not maps or set(maps) - available:
            raise ValueError("No hay registros para los mapas solicitados")
        selected = [row for row in assigned if row["algorithm"] in algorithms and row["sensor"] in sensors and row["map"] in maps]
        summaries = build_summaries(selected, args.threshold)
        contexts = sorted({key[:3] for key in summaries})
        for condition, algorithm, sensor in contexts:
            for name in maps:
                for configuration in configurations[algorithm]:
                    if (condition, algorithm, sensor, name, configuration["id"]) not in summaries:
                        raise ValueError(f"Faltan datos de {algorithm}/{sensor}/{name}/{condition}")
        args.output.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"Asignación validada: {series} series, {len(assigned)} ensayos; no se han leído logs.", flush=True)
    plt.switch_backend("Agg")
    images = []
    all_metrics = [ARRIVAL, *metrics]
    limits = {metric: color_limits(summaries, metric) for metric in all_metrics}
    for condition, algorithm, sensor in contexts:
        folder = args.output / condition / algorithm / sensor
        for family in FAMILIES[algorithm]:
            if args.families and family not in args.families:
                continue
            if algorithm == "nd" and sensor == "sonar" and family == "laser_buffer":
                continue
            if not sweep_configurations(configurations[algorithm], algorithm, family):
                continue
            destination = folder / "sensitivity" / family
            destination.mkdir(parents=True, exist_ok=True)
            for metric in all_metrics:
                fig = plot_sensitivity(summaries, configurations[algorithm], condition, algorithm, sensor, maps, family, metric, args.threshold)
                image = destination / f"{metric}.png"
                fig.savefig(image, dpi=120)
                plt.close(fig)
                images.append(image.relative_to(args.output).as_posix())
            print(f"{algorithm.upper()} / {sensor} / {family}: {len(all_metrics)} gráficas.", flush=True)
        destination = folder / "heatmaps"
        destination.mkdir(parents=True, exist_ok=True)
        for metric in all_metrics:
            fig = plot_heatmap(summaries, configurations[algorithm], condition, algorithm, sensor, maps, metric, limits[metric], args.threshold)
            image = destination / f"{metric}.png"
            fig.savefig(image, dpi=120)
            plt.close(fig)
            images.append(image.relative_to(args.output).as_posix())
    write_tables(args.output, configurations, summaries, images, args.threshold, args.repetitions)
    analysis = {"association": "Orden cronológico y bloques completos; supone los mismos CSV y orden de las pruebas",
                "threshold": args.threshold, "repetitions": args.repetitions, "validated_series": series,
                "sources": {"report": {"path": str(args.report), "sha256": hashlib.sha256(args.report.read_bytes()).hexdigest()},
                            **{algorithm: {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for algorithm, path in paths.items()}},
                "configurations": configurations, "assignments": assigned,
                "metric_cohorts": {metric: "arrivals" if metric in EFFICIENCY else "all_measured" for metric in METRICS},
                "summaries": [{"condition": key[0], "algorithm": key[1], "sensor": key[2], "map": key[3], "configuration": key[4], **value} for key, value in summaries.items()],
                "images": images}
    (args.output / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Total: {len(images)} PNG. Tablas: {args.output / 'comparison.md'}", flush=True)


if __name__ == "__main__":
    main()
