"""Comparación de métricas de VFH y ND con láser y sonar.

Uso: python ploting_logs.py [--algorithms vfh nd] [--maps mapa2 mapa4] [--output carpeta]
Comparativa desde JSON: python ploting_logs.py --compare-report [ruta/report.json]
Las rutas predeterminadas son desde la ubicación de este archivo.
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from metrics import compute_metrics


METRICS = {"final_goal_distance": "Distancia final al objetivo (m)",
           "time": "Tiempo (s)",
           "path_length": "Longitud (m)",
           "stops": "Paradas (nº)",
           "stall_collisions": "Eventos STALL (nº)",
           "smoothness_mean": "Suavidad media (0–1)",
           "smoothness_worst": "Peor suavidad (0–1)",
           "sharp_turns": "Giros bruscos (nº)",
           "sharp_turns_time": "Tiempo en giros bruscos (s)",
           "spot_turns": "Giros sobre el sitio (nº)",
           "spot_turns_time": "Tiempo en giros sobre el sitio (s)"}

ALGORITHMS = ("vfh", "nd")
SENSORS = ("laser", "sonar")
SENSOR_LABELS = ("Láser", "Sonar")
COLORS = ("tab:blue", "tab:orange")


METRIC_CRITERIA = {
    "final_goal_distance": ("min", "Cero es ideal; un valor mayor indica que se termina más lejos del objetivo."),
    "time": ("min", "Menor es más rápido si se alcanza el mismo objetivo. Terminar lejos también puede reducir el tiempo. Se mide entre la primera y la última lectura con movimiento."),
    "path_length": ("min", "Menor es más eficiente si se alcanza el mismo objetivo. Un recorrido incompleto también puede ser corto."),
    "stops": ("min", "Cero indica ausencia de paradas intermedias detectadas; más paradas interrumpen la marcha. Una parada necesaria por seguridad no es un fallo y la parada final queda fuera del tramo analizado."),
    "stall_collisions": ("min", "Cero es preferible; un valor mayor indica más episodios con STALL activo. Este indicador no demuestra por sí solo todos los contactos físicos."),
    "smoothness_mean": ("max", "Más cerca de uno indica cambios de dirección menores en promedio; cero corresponde a una media vuelta entre segmentos. Una suavidad alta no garantiza avance ni llegada."),
    "smoothness_worst": ("max", "Más cerca de uno indica un cambio de dirección más suave incluso en el peor punto del ensayo. La tabla promedia los mínimos de cada ensayo; no muestra el mínimo absoluto de todos los logs."),
    "sharp_turns": ("min", "Menos episodios de giro brusco suelen indicar menos maniobras, siempre que se navegue de forma eficaz y segura. Algunos giros son necesarios para evitar obstáculos."),
    "sharp_turns_time": ("min", "Menos tiempo en giros bruscos suele reducir el coste de las maniobras, si se logra el objetivo con seguridad."),
    "spot_turns": ("min", "Menos giros sobre el sitio suelen indicar menos maniobras sin avance; estos giros pueden ser necesarios para orientarse o evitar obstáculos."),
    "spot_turns_time": ("min", "Menos tiempo girando sobre el sitio suele favorecer el avance, si se logra el objetivo con seguridad.")}


class HelpParser(argparse.ArgumentParser):
    # Mostrar la ayuda completa cuando el comando contiene un error
    def error(self, message):
        print(f"Error: {message}\n", file=sys.stderr)
        self.print_help(file=sys.stderr)
        self.exit(2)


def load_goals(path):
    # Leer las coordenadas del objetivo de cada mapa
    goals = {}
    with open(path, encoding="utf-8-sig") as file:
        for line in file:
            if not line.strip():
                continue
            name, destination = line.split(",", 1)
            goals[Path(name).stem] = tuple(json.loads(destination)[:2])
    return goals


def find_logs(folder):
    # Obtener los logs de la carpeta en orden alfabético
    return sorted(Path(folder).glob("*.log"))


def log_info(path):
    # Extraer datos del nombre del log
    parts = Path(path).stem.split("_")
    return {"map": parts[0],
            "algorithm": parts[1],
            "sensor": parts[2],
            "iteration": int(parts[3])}


def log_metrics(path, goals):
    # Calcular las métricas usando el objetivo del mapa del log
    info = log_info(path)
    return compute_metrics(path, goals[info["map"]])


def collect_metrics(paths, goals, skipped=None):
    # Reunir los datos y las métricas de los logs con movimiento
    results = []
    skipped = [] if skipped is None else skipped
    for path in paths:
        try:
            values = log_metrics(path, goals)
        except (OSError, ValueError, IndexError) as error:
            skipped.append({"log": str(path), **log_info(path), "reason": str(error)})
            continue
        if values is None:
            skipped.append({"log": str(path), **log_info(path), "reason": "Sin movimiento"})
            continue
        results.append({"log": Path(path).name, **log_info(path),
                        **{metric: values[metric] for metric in METRICS}})
    return results


def metric_values(results, metric, map_name, sensor, algorithm="vfh"):
    # Seleccionar los valores sin mezclar algoritmos, mapas ni sensores
    return [row[metric] for row in results
            if row["map"] == map_name and row["sensor"] == sensor
            and row["algorithm"] == algorithm
            and np.isfinite(row[metric])]


def plot_metric_bars(results, metric, map_name, label, algorithm="vfh"):
    # Comparar la media y la desviación estándar de una métrica
    data = [metric_values(results, metric, map_name, sensor, algorithm)
            for sensor in SENSORS]
    means = [np.mean(values) if len(values) else np.nan for values in data]
    stds = [np.std(values) if len(values) else 0 for values in data]
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar([0, 1], means, yerr=stds, capsize=5, color=COLORS)
    ax.set(title=f"{label}\n{algorithm.upper()} · {map_name} · media ± desviación estándar",
           xlabel="Sensor", ylabel=label)
    finish_axes(ax, data)
    fig.tight_layout()
    return fig


def plot_metric_points(results, metric, map_name, label, algorithm="vfh"):
    # Mostrar una métrica de cada ensayo, agrupada por sensor
    data = [metric_values(results, metric, map_name, sensor, algorithm)
            for sensor in SENSORS]
    fig, ax = plt.subplots(figsize=(8, 5))
    rng = np.random.default_rng(42)
    for i, values in enumerate(data):
        positions = rng.uniform(i - 0.12, i + 0.12, len(values))
        ax.scatter(positions, values, alpha=0.6, s=22, color=COLORS[i])
    ax.set(title=f"{label}\n{algorithm.upper()} · {map_name} · cada punto es un ensayo",
           xlabel="Sensor", ylabel=label)
    finish_axes(ax, data)
    fig.tight_layout()
    return fig


def finish_axes(ax, data):
    # Mostrar el número de valores válidos y señalar grupos sin datos
    ax.set_xticks([0, 1], [f"{name}\n(n={len(values)})"
                          for name, values in zip(SENSOR_LABELS, data)])
    ax.set_xlim(-0.5, 1.5)
    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)
    for i, values in enumerate(data):
        if not len(values):
            ax.text(i, 0.5, "Sin datos válidos", ha="center", va="center",
                    transform=ax.get_xaxis_transform())
    if not any(len(values) for values in data):
        ax.set_ylim(0, 1)
        ax.set_yticks([])


def save_plots(results, map_name, folder, algorithm="vfh"):
    # Guardar ambas representaciones de cada métrica y liberar las figuras
    folder = Path(folder) / algorithm / map_name
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for metric, label in METRICS.items():
        for kind, plot in (("bars", plot_metric_bars), ("points", plot_metric_points)):
            fig = plot(results, metric, map_name, label, algorithm)
            fig.savefig(folder / f"{metric}_{kind}.png", dpi=150)
            plt.close(fig)
            count += 1
    return count


def comparison_stats(results, algorithm, maps, threshold):
    # Resumir las distancias disponibles, agrupando láser y sonar
    distances = [row["final_goal_distance"] for row in results
                 if row["algorithm"] == algorithm and row["map"] in maps
                 and row["sensor"] in SENSORS
                 and row["final_goal_distance"] is not None
                 and np.isfinite(row["final_goal_distance"])]
    near = sum(distance <= threshold for distance in distances)
    return {"count": len(distances), "near": near,
            "rate": near / len(distances) if distances else None,
            "distance": float(np.mean(distances)) if distances else None}


def comparison_winner(stats):
    # Comparar proporciones de llegada, sin favorecer al grupo con más ensayos
    vfh, nd = stats["vfh"], stats["nd"]
    if not vfh["count"] or not nd["count"]:
        return "No evaluable"
    if not vfh["near"] and not nd["near"]:
        return "Ninguno cumple el objetivo"
    difference = vfh["near"] * nd["count"] - nd["near"] * vfh["count"]
    return "VFH" if difference > 0 else "ND" if difference < 0 else "Empate en llegadas"


def comparison_arrivals(stats):
    # Mostrar el numerador, el denominador y el porcentaje en una celda
    if not stats["count"]:
        return "Sin métricas"
    return f'{stats["near"]}/{stats["count"]} ({100 * stats["rate"]:.1f} %)'.replace(".", ",")


def metric_comparison_stats(results, algorithm, maps, metric):
    # Resumir una métrica ya calculada, sin convertir valores ausentes en ceros
    values = [row[metric] for row in results
              if row["algorithm"] == algorithm and row["map"] in maps
              and row["sensor"] in SENSORS and row.get(metric) is not None
              and np.isfinite(row[metric])]
    return {"count": len(values),
            "mean": float(np.mean(values)) if values else None,
            "std": float(np.std(values)) if values else None}


def metric_comparison_value(stats, precision):
    # Mostrar la media, la desviación estándar y el tamaño de la muestra
    if not stats["count"]:
        return "Sin datos (n=0)"
    return (f'{stats["mean"]:.{precision}f} ± {stats["std"]:.{precision}f} '
            f'(n={stats["count"]})').replace(".", ",")


def metric_comparison_winner(stats, preference, precision):
    # Comparar solo las medias; no establecer un ganador global de navegación
    if any(not stats[algorithm]["count"] for algorithm in ALGORITHMS):
        return "No evaluable"
    if preference not in ("min", "max"):
        return "Sin criterio definido"
    if round(stats["vfh"]["mean"], precision) == round(stats["nd"]["mean"], precision):
        return "Empate a la precisión mostrada"
    best = min if preference == "min" else max
    return best(ALGORITHMS, key=lambda algorithm: stats[algorithm]["mean"]).upper()


def metric_comparisons_markdown(results, maps):
    # Crear una guía y una tabla por cada clave de METRICS
    lines = ["", "## Interpretación de las métricas", "",
             "Las tablas siguientes utilizan todos los ensayos con valores válidos, incluidos los que terminan lejos del objetivo.",
             "Se muestra media ± desviación estándar poblacional (DE), con el número de valores válidos n.",
             "Una DE menor indica más regularidad entre ensayos; no implica por sí sola un mejor resultado.",
             "La última columna compara únicamente las medias observadas: no decide cuál es el mejor algoritmo de navegación.",
             "Los recuentos son episodios según los umbrales de metrics.py; los giros no son vueltas completas.", "",
             "| Métrica | Valor preferible | Interpretación |",
             "|---|---|---|"]
    for metric, label in METRICS.items():
        preference, explanation = METRIC_CRITERIA.get(metric, (None, "No se ha definido cómo valorar esta métrica."))
        direction = {"min": "Menor", "max": "Mayor"}.get(preference, "Sin criterio definido")
        lines.append(f"| {label} (`{metric}`) | {direction} | {explanation} |")

    lines.extend(["", "## Tablas por métrica", "",
                  "La fila global incluye solo los mapas con valores disponibles de ambos algoritmos para esa métrica.",
                  "Las medias globales mezclan escenarios: deben interpretarse junto a las filas por mapa y a la proporción de llegadas."])
    for metric, label in METRICS.items():
        preference = METRIC_CRITERIA.get(metric, (None, ""))[0]
        heading = {"min": "Menor media observada", "max": "Mayor media observada"}.get(preference, "Comparación de medias")
        precision = 4 if metric.startswith("smoothness_") or metric in ("stops", "stall_collisions") else 3
        stats = {name: {algorithm: metric_comparison_stats(results, algorithm, [name], metric)
                        for algorithm in ALGORITHMS} for name in maps}
        lines.extend(["", f"### {label} (`{metric}`)", "",
                      f"| Mapa | VFH: media ± DE (n) | ND: media ± DE (n) | {heading} |",
                      "|---|---:|---:|---|"])
        for name in maps:
            map_label = name.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {map_label} | {metric_comparison_value(stats[name]['vfh'], precision)} | "
                         f"{metric_comparison_value(stats[name]['nd'], precision)} | "
                         f"{metric_comparison_winner(stats[name], preference, precision)} |")
        common = [name for name in maps if all(stats[name][algorithm]["count"] for algorithm in ALGORITHMS)]
        overall = {algorithm: metric_comparison_stats(results, algorithm, common, metric)
                   for algorithm in ALGORITHMS}
        scope = "1 mapa común" if len(common) == 1 else f"{len(common)} mapas comunes"
        lines.append(f"| Global ({scope}) | {metric_comparison_value(overall['vfh'], precision)} | "
                     f"{metric_comparison_value(overall['nd'], precision)} | "
                     f"{metric_comparison_winner(overall, preference, precision)} |")
    return lines


def comparison_markdown(path, threshold=0.5):
    """Leer report.json y comparar llegadas y todas las métricas en Markdown."""
    if not np.isfinite(threshold) or threshold < 0:
        raise ValueError("El umbral debe ser un número finito mayor o igual que cero")
    with open(path, encoding="utf-8-sig") as file:
        report = json.load(file)
    if not isinstance(report, dict) or not isinstance(report.get("algorithms"), dict) or not isinstance(report.get("results"), list):
        raise ValueError("El informe debe contener algorithms y results con el formato de report.json")

    results = report["results"]
    maps = sorted({name for algorithm in ALGORITHMS
                   for name in report["algorithms"].get(algorithm, {})})
    stats = {name: {algorithm: comparison_stats(results, algorithm, [name], threshold)
                    for algorithm in ALGORITHMS} for name in maps}
    limit = f"{threshold:g}".replace(".", ",")
    lines = ["# Comparativa de VFH y ND", "",
             f"Criterio: terminar a una distancia final ≤ {limit} m del objetivo.",
             "Se agrupan láser y sonar. Los porcentajes usan los ensayos con distancia final válida.",
             "Sin métricas no equivale a cero llegadas en ensayos evaluables.", "",
             "| Mapa | VFH: cercanos / analizados | ND: cercanos / analizados | Mejor resultado |",
             "|---|---:|---:|---|"]
    for name in maps:
        label = name.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {label} | {comparison_arrivals(stats[name]['vfh'])} | "
                     f"{comparison_arrivals(stats[name]['nd'])} | {comparison_winner(stats[name])} |")

    # Usar los mismos mapas para ambos algoritmos en el resumen global
    common = [name for name in maps if all(stats[name][algorithm]["count"] for algorithm in ALGORITHMS)]
    lines.extend(["", "## Comparación general", ""])
    if not common:
        lines.append("No hay mapas con métricas de ambos algoritmos para una comparación general.")
    else:
        lines.extend([f"Mapas incluidos: {', '.join(common)}.",
                      "Los mapas sin métricas de alguno de los algoritmos quedan fuera de este resumen.", "",
                      "| Algoritmo | Ensayos analizados | Cercanos al objetivo | Distancia final media (m) |",
                      "|---|---:|---:|---:|"])
        overall = {algorithm: comparison_stats(results, algorithm, common, threshold)
                   for algorithm in ALGORITHMS}
        for algorithm, values in overall.items():
            distance = f'{values["distance"]:.2f}'.replace(".", ",")
            lines.append(f"| {algorithm.upper()} | {values['count']} | "
                         f"{comparison_arrivals(values)} | {distance} |")
        lines.extend(["", f"Mejor resultado global según la proporción de llegadas: **{comparison_winner(overall)}**."])
    lines.extend(metric_comparisons_markdown(results, maps))
    return "\n".join(lines) + "\n"


def main():
    # Resolver las rutas desde el script, independientemente de dónde se ejecute
    here = Path(__file__).resolve().parent
    root = here.parent
    parser = HelpParser(
        prog=f"python {Path(__file__).name}", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False,
        epilog="""Ejemplos:
  python ploting_logs.py
  python ploting_logs.py --algorithms nd
  python ploting_logs.py --algorithms vfh nd --maps mapa2 mapa4
  python ploting_logs.py --output \"mis graficas\"
  python ploting_logs.py --compare-report
  python ploting_logs.py --compare-report plots/report.json --threshold 0.5

Todas las opciones son opcionales. Sin opciones se procesan ambos algoritmos y todos los mapas.
Con --compare-report solo se lee el JSON y se guarda comparison.md; no se procesan logs.
Usa --help o -h para consultar esta ayuda.
""")
    parser.add_argument("--logs", type=Path, default=root / "logs",
                        help="Carpeta que contiene vfh_laser, vfh_sonar, nd_laser y nd_sonar")
    parser.add_argument("--algorithms", nargs="+", choices=ALGORITHMS, default=ALGORITHMS,
                        help="Algoritmos a representar; por defecto, vfh y nd")
    parser.add_argument("--goals", type=Path,
                        default=root / "playerstage-docker/client/destination.csv",
                        help="Fichero con los objetivos de los mapas")
    parser.add_argument("--output", type=Path, default=here / "plots",
                        help="Carpeta de salida de las gráficas, report.json y comparison.md")
    parser.add_argument("--maps", nargs="+", help="Mapas a representar; por defecto, todos")
    parser.add_argument("--compare-report", type=Path, nargs="?", const=here / "plots/report.json",
                        help="Generar tablas Markdown de llegadas y METRICS desde un JSON; por defecto, plots/report.json")
    parser.add_argument("--threshold", type=float, default=0.5,
                        help="Distancia de llegada en metros para --compare-report; por defecto, 0.5")
    args = parser.parse_args()

    # Este modo utiliza únicamente los datos ya calculados en el informe
    if args.compare_report is not None:
        try:
            markdown = comparison_markdown(args.compare_report, args.threshold)
            args.output.mkdir(parents=True, exist_ok=True)
            destination = args.output / "comparison.md"
            destination.write_text(markdown, encoding="utf-8")
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.error(f"No se pudo generar la comparativa: {error}")
        print(f"Comparativa guardada: {destination.resolve()}")
        return
    if args.threshold != 0.5:
        parser.error("--threshold se utiliza junto con --compare-report")

    # Usar un backend sin ventanas para generar todas las imágenes por lotes
    plt.switch_backend("Agg")
    try:
        goals = load_goals(args.goals)
    except (OSError, ValueError) as error:
        parser.error(f"No se pudo leer el fichero de objetivos '{args.goals}': {error}")
    algorithms = list(dict.fromkeys(args.algorithms))
    paths = [path for algorithm in algorithms for sensor in SENSORS
             for path in find_logs(args.logs / f"{algorithm}_{sensor}")]
    if not paths:
        parser.error(f"No se encontraron logs de {', '.join(algorithms)} en {args.logs}")
    missing = set(algorithms) - {log_info(path)["algorithm"] for path in paths}
    if missing:
        parser.error(f"Algoritmos sin logs: {', '.join(sorted(missing))}")
    available = {log_info(path)["map"] for path in paths}
    maps = sorted(set(args.maps) if args.maps else available)
    if set(maps) - available:
        parser.error(f"Mapas sin logs: {', '.join(sorted(set(maps) - available))}")
    if set(maps) - goals.keys():
        parser.error(f"Mapas sin objetivo: {', '.join(sorted(set(maps) - goals.keys()))}")

    # Procesar por algoritmo y mapa para no mezclar los resultados
    try:
        args.output.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        parser.error(f"No se pudo crear la carpeta de salida '{args.output}': {error}")
    results, skipped, summary = [], [], {}
    count = 0
    for algorithm in algorithms:
        summary[algorithm] = {}
        for map_name in maps:
            selected = [path for path in paths if log_info(path)["map"] == map_name
                        and log_info(path)["algorithm"] == algorithm]
            if not selected:
                continue
            print(f"{algorithm.upper()} · {map_name}: procesando {len(selected)} logs...", flush=True)
            rows = collect_metrics(selected, goals, skipped)
            count += save_plots(rows, map_name, args.output, algorithm)
            results.extend(rows)
            summary[algorithm][map_name] = {
                "logs": len(selected), "with_metrics": len(rows),
                "by_sensor": {sensor: sum(row["sensor"] == sensor for row in rows)
                              for sensor in SENSORS}}
            print(f"  {len(rows)} con métricas; {2 * len(METRICS)} gráficas guardadas.", flush=True)

    # Guardar los resultados seleccionados y los motivos de exclusión
    clean = [{key: None if isinstance(value, float) and not np.isfinite(value) else value
              for key, value in row.items()} for row in results]
    report = {"metrics": METRICS, "algorithms": summary, "plots": count,
              "results": clean, "skipped": skipped}
    with open(args.output / "report.json", "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"Total: {count} gráficas; {len(results)} logs con métricas; {len(skipped)} omitidos.")
    print(f"Salida: {args.output.resolve()}")


if __name__ == "__main__":
    main()
