import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from common import ALGORITHMS, COLORS, SENSORS, find_logs    # Antes que log_parser
from log_parser import parse_log, parse_result, X, Y
from plot_decision import save

WORLDS = Path(__file__).resolve().parents[3] / "playerstage-docker" / "worlds"


def save_trajectories(logs, goals, folder):
    # Mapear trayectorias sobre el mapa, agrupadas por mapa y por (sensor, algoritmo)
    maps = {}
    for path, info in find_logs(logs):
        run = load_trajectory(path)
        if run:
            panels = maps.setdefault(info["mapa"], {})
            panels.setdefault((info["sensor"], info["algoritmo"]), []).append(run)

    folder.mkdir(parents=True, exist_ok=True)
    for name, panels in maps.items():
        plot_map(name, panels, goals[name], folder / f"{name}.png")


def load_trajectory(path):
    # Trayectoria del log (odometría) y posición final real de Stage (None si el log no la tiene)
    pose = parse_log(path)[0]
    if not len(pose):
        return None
    result = parse_result(path)
    return pose[:, [X, Y]], (result or {}).get("real_end")


def draw_runs(ax, runs, goal, color, zorder=1):
    # Trayectorias de las pruebas y marcas de inicio, final y objetivo
    for points, _ in runs:
        ax.plot(*points.T, color=color, alpha=0.25, linewidth=0.8, zorder=zorder)

    starts, ends = (np.array([points[i] for points, _ in runs]) for i in (0, -1))
    real_ends = np.array([end for _, end in runs if end is not None])
    estimated = len(real_ends) > 0

    ax.scatter(*starts.T, s=60, facecolors="none", edgecolors="green", label="Inicio", zorder=zorder + 1)
    ax.scatter(*ends.T, s=20, color=color, label="Final (odometría)" if estimated else "Final", zorder=zorder + 1)
    if estimated:
        ax.scatter(*real_ends.T, s=28, marker="x", color="black", linewidths=1,
                   label="Final real (Stage)", zorder=zorder + 2)
    ax.scatter(*goal, marker="*", s=170, color="#c62828", label="Objetivo", zorder=zorder + 3)


def load_map(name):
    # Prepara el fondo para el plot, cargando el mapa
    block = re.search(r"(?ms)^map\s*\((.*?)^\)", (WORLDS / f"{name}.world").read_text(encoding="utf-8-sig"))[1]
    bitmap = re.search(r'bitmap\s+"([^"]+)"', block)[1]
    width, height = map(float, re.search(r"size\s*\[([^]]+)\]", block)[1].split())

    # Stage considera ocupado un píxel oscuro y ajusta al tamaño solo la zona con obstáculos
    occupied = np.array(Image.open(WORLDS / bitmap).convert("RGB"))[:, :, 0] <= 127
    rows, columns = np.where(occupied)
    occupied = occupied[rows.min():rows.max() + 1, columns.min():columns.max() + 1]
    return occupied, (-width / 2, width / 2, -height / 2, height / 2)


def plot_map(name, panels, goal, path):
    # Carga el mapa que se va a dibujar
    image, extent = load_map(name)
    keys = sorted(panels, key=lambda key: (key[0], ALGORITHMS.index(key[1])))
    fig, axes = plt.subplots(1, len(keys), figsize=(6 * len(keys), 6.5), squeeze=False)

    for ax, (sensor, algorithm) in zip(axes[0], keys):
        # Para cada par (sensor, algoritmo), se dibuja el mapa con las trayectorias
        runs = panels[(sensor, algorithm)]
        color = COLORS[ALGORITHMS.index(algorithm)]
        ax.imshow(image, cmap="gray_r", extent=extent, interpolation="nearest")
        draw_runs(ax, runs, goal, color, zorder=2)
        ax.set(title=f"{algorithm.upper()} · {SENSORS[sensor]}: {len(runs)} pruebas",
               xlabel="x (m)", ylabel="y (m)")
        ax.legend(loc="upper right", fontsize=8)

    fig.suptitle(f"Trayectorias en {name}")
    save(fig, path)
