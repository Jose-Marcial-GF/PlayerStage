"""Dibujar las trayectorias registradas sobre los mapas de Stage.

Uso: python plot_trajectories.py [--maps mapa2 mapa4] [--algorithms vfh nd]
Salida: outputs/trayectories/<algoritmo>/<mapa>.png, relativa a este script.
Cada imagen muestra todos los ensayos, separados en paneles por sensor.
"""

import json
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.transforms import Affine2D
from PIL import Image

from log_parser import INTERFACE, TYPE, SUBTYPE, PAYLOAD, DATA_MESSAGE, POSE_VALUES
from ploting_logs import (ALGORITHMS, SENSORS, SENSOR_LABELS, COLORS,
                         HelpParser, find_logs, log_info, load_goals)


def read_trajectory(path, position_index=0):
    # Leer solo position2d: no se necesitan lecturas de láser ni sonar
    points = []
    with open(path, encoding="utf-8-sig") as file:
        for number, line in enumerate(file, 1):
            fields = line.split(maxsplit=PAYLOAD)
            if (len(fields) <= PAYLOAD or fields[INTERFACE] != "position2d"
                    or fields[TYPE:SUBTYPE + 1] != DATA_MESSAGE):
                continue
            if int(fields[4]) != position_index:
                continue
            values = fields[PAYLOAD].split()
            if len(values) != POSE_VALUES:
                raise ValueError(f"Línea {number}: posición incompleta")
            point = [float(values[0]), float(values[1])]
            if not np.isfinite(point).all():
                raise ValueError(f"Línea {number}: posición no finita")
            points.append(point)
    if not points:
        raise ValueError(f"Sin posiciones de position2d:{position_index}")
    points = np.array(points, float)
    # Quitar solo repeticiones consecutivas, conservando la geometría del recorrido
    changed = np.r_[True, np.any(np.diff(points, axis=0) != 0, axis=1)]
    return points[changed]


def vector_property(text, name, default=None):
    # Leer un vector como size [20 20] o pose [0 0 0]
    match = re.search(rf"\b{re.escape(name)}\s*\[([^]]+)\]", text)
    if match is None:
        if default is None:
            raise ValueError(f"Falta la propiedad {name} en el mapa")
        return np.array(default, float)
    return np.array([float(value) for value in match.group(1).split()])


def load_map(path):
    # Leer la imagen y la geometría del bloque map(...) del fichero .world
    path = Path(path)
    text = re.sub(r"#.*", "", path.read_text(encoding="utf-8-sig"))
    match = re.search(r"(?m)^\s*map\s*\((.*?)\)", text, re.DOTALL)
    if match is None:
        raise ValueError(f"No hay un bloque map(...) en {path}")
    block = match.group(1)
    bitmap = re.search(r'\bbitmap\s+"([^"]+)"', block)
    if bitmap is None:
        raise ValueError(f"Falta el bitmap del mapa en {path}")
    size = vector_property(block, "size")
    pose = vector_property(block, "pose", [0, 0, 0])
    if len(size) != 2 or not np.isfinite(size).all() or np.any(size <= 0):
        raise ValueError(f"Tamaño del mapa inválido en {path}")
    if len(pose) != 3 or not np.isfinite(pose).all():
        raise ValueError(f"Pose del mapa inválida en {path}")
    image_path = (path.parent / bitmap.group(1)).resolve()
    with Image.open(image_path) as image:
        # Stage 2.1.1 considera ocupado un píxel si su canal rojo es <= 127
        occupied = np.array(image.convert("RGB"))[:, :, 0] <= 127
    rows, columns = np.where(occupied)
    if not len(rows):
        raise ValueError(f"El bitmap no contiene obstáculos: {image_path}")
    # Stage normaliza los polígonos ocupados a size, no la imagen con márgenes
    occupied = occupied[rows.min():rows.max() + 1, columns.min():columns.max() + 1]
    width, height = size
    extent = [-width / 2, width / 2, -height / 2, height / 2]
    transform = Affine2D().rotate_deg(pose[2]).translate(pose[0], pose[1])
    corners = transform.transform([[-width / 2, -height / 2], [width / 2, -height / 2],
                                   [width / 2, height / 2], [-width / 2, height / 2]])
    template = path.parent / "map.inc"
    defaults = template.read_text(encoding="utf-8-sig") if template.exists() else ""
    boundary = re.search(r"\bboundary\s+([01])", block) or re.search(r"\bboundary\s+([01])", defaults)
    return {"image": occupied, "bitmap": str(image_path), "size": size,
            "extent": extent, "transform": transform, "corners": corners,
            "boundary": bool(boundary and boundary.group(1) == "1")}


def load_trajectories(paths, position_index, skipped, records):
    # Conservar también los ensayos sin desplazamiento: se verá su posición
    runs = []
    for path in paths:
        try:
            points = read_trajectory(path, position_index)
        except (OSError, ValueError) as error:
            skipped.append({"log": str(path), **log_info(path), "reason": str(error)})
            continue
        runs.append(points)
        records.append({"log": str(path), **log_info(path), "points": len(points),
                        "start": points[0].tolist(), "end": points[-1].tolist(),
                        "stationary": len(points) == 1})
    return runs


def plot_trajectories(model, runs, map_name, algorithm, goal, sensors):
    # Dibujar un panel por sensor, con la misma escala y límites en metros
    fig, axes = plt.subplots(1, len(sensors), figsize=(7 * len(sensors), 8), squeeze=False)
    bounds = [model["corners"], np.array([goal])]
    for trajectories in runs.values():
        bounds.extend(np.array([points.min(axis=0), points.max(axis=0)]) for points in trajectories)
    bounds = np.vstack(bounds)
    lower, upper = bounds.min(axis=0) - 0.4, bounds.max(axis=0) + 0.4
    for ax, sensor in zip(axes[0], sensors):
        index = SENSORS.index(sensor)
        color = COLORS[index]
        transform = model["transform"] + ax.transData
        ax.imshow(model["image"], cmap="gray_r", vmin=0, vmax=1, origin="upper",
                  extent=model["extent"], interpolation="nearest", transform=transform)
        if model["boundary"]:
            width, height = model["size"]
            ax.add_patch(Rectangle((-width / 2, -height / 2), width, height,
                                   fill=False, edgecolor="black", linewidth=1, transform=transform))
        trajectories = runs[sensor]
        for points in trajectories:
            ax.plot(points[:, 0], points[:, 1], color=color, alpha=0.18, linewidth=0.8, zorder=2)
        if trajectories:
            starts = np.array([points[0] for points in trajectories])
            ends = np.array([points[-1] for points in trajectories])
            ax.scatter(ends[:, 0], ends[:, 1], s=15, color=color, alpha=0.65, zorder=3)
            ax.scatter(starts[:, 0], starts[:, 1], s=65, marker="o", facecolors="none",
                       edgecolors="#198038", linewidths=1.5, zorder=4)
        else:
            ax.text(0.5, 0.5, "Sin posiciones válidas", transform=ax.transAxes,
                    ha="center", va="center", bbox={"facecolor": "white", "alpha": 0.9})
        ax.scatter(*goal, marker="*", s=170, color="#c62828", edgecolors="white", linewidths=0.5, zorder=5)
        stationary = sum(len(points) == 1 for points in trajectories)
        ax.set(title=f"{SENSOR_LABELS[index]}: {len(trajectories)} ensayos\n{stationary} sin cambio de posición",
               xlabel="x (m)", ylabel="y (m)", xlim=(lower[0], upper[0]), ylim=(lower[1], upper[1]))
        ax.set_aspect("equal")
        ax.grid(alpha=0.12)
    handles = [Line2D([], [], color=COLORS[SENSORS.index(sensor)],
                      label=f"Trayectorias {SENSOR_LABELS[SENSORS.index(sensor)].lower()}") for sensor in sensors]
    handles.extend([Line2D([], [], marker="o", color="none", markeredgecolor="#198038", label="Inicio"),
                    Line2D([], [], marker="o", color="#555555", linestyle="none", label="Final"),
                    Line2D([], [], marker="*", color="#c62828", linestyle="none", markersize=11, label="Objetivo")])
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=len(handles), fontsize=10)
    fig.suptitle(f"{algorithm.upper()} · {map_name}\nTrayectorias registradas sobre el mapa", fontsize=14)
    fig.tight_layout(rect=(0, 0.09, 1, 0.94))
    return fig


def main():
    here = Path(__file__).resolve().parent
    root = here.parent
    parser = HelpParser(prog=f"python {Path(__file__).name}", description=__doc__, allow_abbrev=False)
    parser.add_argument("--logs", type=Path, default=root / "logs", help="Carpeta con los logs por algoritmo y sensor")
    parser.add_argument("--worlds", type=Path, default=root / "playerstage-docker/worlds", help="Carpeta de mapas .world y bitmaps")
    parser.add_argument("--goals", type=Path, default=root / "playerstage-docker/client/destination.csv", help="Objetivos de los mapas")
    parser.add_argument("--output", type=Path, default=here / "outputs/trayectories", help="Carpeta de salida de imágenes y report.json")
    parser.add_argument("--algorithms", nargs="+", choices=ALGORITHMS, default=ALGORITHMS, help="Algoritmos a dibujar")
    parser.add_argument("--sensors", nargs="+", choices=SENSORS, default=SENSORS, help="Sensores a dibujar")
    parser.add_argument("--maps", nargs="+", help="Mapas a dibujar; por defecto, todos")
    parser.add_argument("--position-index", type=int, default=0, help="Índice del dispositivo position2d; por defecto, 0")
    args = parser.parse_args()
    if args.position_index < 0:
        parser.error("--position-index debe ser mayor o igual que cero")
    algorithms = list(dict.fromkeys(args.algorithms))
    sensors = list(dict.fromkeys(args.sensors))
    paths = [(path, log_info(path)) for algorithm in algorithms for sensor in sensors
             for path in find_logs(args.logs / f"{algorithm}_{sensor}")]
    if not paths:
        parser.error(f"No hay logs en {args.logs}")
    available = {info["map"] for _, info in paths}
    maps = sorted(set(args.maps) if args.maps else available)
    if set(maps) - available:
        parser.error(f"Mapas sin logs: {', '.join(sorted(set(maps) - available))}")
    missing = set(algorithms) - {info["algorithm"] for _, info in paths}
    if missing:
        parser.error(f"Algoritmos sin logs: {', '.join(sorted(missing))}")
    try:
        goals = load_goals(args.goals)
        models = {name: load_map(args.worlds / f"{name}.world") for name in maps}
        if set(maps) - goals.keys():
            raise ValueError(f"Mapas sin objetivo: {', '.join(sorted(set(maps) - goals.keys()))}")
        args.output.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    plt.switch_backend("Agg")
    records, skipped, images, summary = [], [], [], {}
    for algorithm in algorithms:
        folder = args.output / algorithm
        folder.mkdir(parents=True, exist_ok=True)
        summary[algorithm] = {}
        for name in maps:
            selected = {sensor: [path for path, info in paths if info["algorithm"] == algorithm
                                 and info["map"] == name and info["sensor"] == sensor] for sensor in sensors}
            print(f"{algorithm.upper()} · {name}: leyendo {sum(map(len, selected.values()))} logs...", flush=True)
            runs = {sensor: load_trajectories(selected[sensor], args.position_index, skipped, records) for sensor in sensors}
            fig = plot_trajectories(models[name], runs, name, algorithm, goals[name], sensors)
            destination = folder / f"{name}.png"
            fig.savefig(destination, dpi=150)
            plt.close(fig)
            images.append(str(destination.relative_to(args.output)))
            summary[algorithm][name] = {sensor: {"logs": len(selected[sensor]), "plotted": len(runs[sensor]),
                                                "stationary": sum(len(points) == 1 for points in runs[sensor])} for sensor in sensors}
            print(f"  {sum(map(len, runs.values()))} trayectorias; imagen guardada.", flush=True)
    report = {"position_index": args.position_index, "maps": summary, "images": images,
              "trajectories": records, "skipped": skipped}
    with open(args.output / "report.json", "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"Total: {len(images)} imágenes, {len(records)} trayectorias y {len(skipped)} logs omitidos.")
    print(f"Salida: {args.output.resolve()}")


if __name__ == "__main__":
    main()
