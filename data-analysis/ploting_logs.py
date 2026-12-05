"""Comparación de métricas de VFH y ND con láser y sonar.

Uso: python ploting_logs.py [--algorithms vfh nd] [--maps mapa2 mapa4] [--output carpeta]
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

Todas las opciones son opcionales. Sin opciones se procesan ambos algoritmos y todos los mapas.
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
                        help="Carpeta de salida de las gráficas y report.json")
    parser.add_argument("--maps", nargs="+", help="Mapas a representar; por defecto, todos")
    args = parser.parse_args()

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
