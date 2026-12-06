"""Trayectorias de un mapa con obstáculos móviles y el recorrido de cada obstáculo.

Uso: python plot_obstacles.py <logs> <objetivos.csv> <salida> [mapa]     (mapa por defecto: mapa1-mov)

<logs> es la carpeta con una subcarpeta por caso (vfh_laser, nd_sonar...), como en plot_metrics.py.
Genera <salida>/<mapa>_obstaculos.png.
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

sys.path.append(str(Path(__file__).resolve().parents[1]))
from common import ALGORITHMS, COLORS, SENSORS, find_logs, load_goals
from log_parser import parse_log, parse_obstacles, X, Y
from plot_decision import save
from plot_trajectories import load_map

SIDE = 1.0                                                      # Tamaño del obstáculo móvil
OBSTACLE_COLORS = ["#1f4fbf", "#2e9e44", "#e08a00"]


def main():
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    logs, goals_path, output = map(Path, sys.argv[1:4])
    name = sys.argv[4] if len(sys.argv) == 5 else "mapa1-mov"

    plt.switch_backend("Agg")
    panels, routes = load_runs(logs, name)
    output.mkdir(parents=True, exist_ok=True)
    plot_obstacles(name, panels, routes, load_goals(goals_path)[name], output / f"{name}_obstaculos.png")


def load_runs(folder, name):
    # Trayectorias del robot y posiciones de cada obstáculo
    panels, tracks = {}, {}
    for path, info in find_logs(folder):
        if info["mapa"] == name:
            panels.setdefault((info["sensor"], info["algoritmo"]), []).append(parse_log(path)[0][:, [X, Y]])
            for index, track in parse_obstacles(path).items():
                tracks.setdefault(index, []).append(track[:, 1:])
    if not panels:
        sys.exit(f"No hay logs de {name} en {folder}")

    # Recorrido de cada obstáculo (posición inicial y punto más lejano)
    routes = []
    for index in sorted(tracks):
        start, points = tracks[index][0][0], np.vstack(tracks[index])
        routes.append((start, points[np.argmax(np.hypot(*(points - start).T))]))
    return panels, routes


def plot_obstacles(name, panels, routes, goal, path):
    image, extent = load_map(name)
    keys = sorted(panels, key=lambda key: (key[0], ALGORITHMS.index(key[1])))
    fig, axes = plt.subplots(1, len(keys), figsize=(6 * len(keys), 6.8), squeeze=False)

    for ax, (sensor, algorithm) in zip(axes[0], keys):
        # Dibuja el mapa, las trayectorias del robot y los recorridos de los obstáculos
        runs = panels[(sensor, algorithm)]
        color = COLORS[ALGORITHMS.index(algorithm)]
        ax.imshow(image, cmap="gray_r", extent=extent, interpolation="nearest")
        draw_routes(ax, routes)
        for points in runs:
            ax.plot(*points.T, color=color, alpha=0.25, linewidth=0.8, zorder=3)

        # Marca punto inicial, final y objetivo
        starts, ends = (np.array([points[i] for points in runs]) for i in (0, -1))
        ax.scatter(*starts.T, s=60, facecolors="none", edgecolors="green", label="Inicio", zorder=4)
        ax.scatter(*ends.T, s=20, color=color, label="Final", zorder=4)
        ax.scatter(*goal, marker="*", s=170, color="#c62828", label="Objetivo", zorder=5)
        ax.set(title=f"{algorithm.upper()} · {SENSORS[sensor]}: {len(runs)} pruebas",
               xlabel="x (m)", ylabel="y (m)")

    # Leyenda
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=len(labels), fontsize=9)
    fig.suptitle(f"Trayectorias en {name} y recorrido de los obstáculos móviles\n")
    fig.subplots_adjust(bottom=0.19)
    save(fig, path)


def draw_routes(ax, routes):
    for k, ((start, end), color) in enumerate(zip(routes, OBSTACLE_COLORS), 1):
        # Dibuja un cuadrado en la posición inicial, una franja para la zona que barre, y una flecha para representar el movimiento
        normal = np.array([start[1] - end[1], end[0] - start[0]]) / np.linalg.norm(end - start) * SIDE / 2
        ax.fill(*np.array([start + normal, end + normal, end - normal, start - normal]).T,
                color=color, alpha=0.15, linewidth=0, zorder=1)
        ax.annotate("", xy=end, xytext=start, arrowprops=dict(arrowstyle="-|>", color=color, lw=1.6))
        ax.add_patch(Rectangle(start - SIDE / 2, SIDE, SIDE, facecolor=color, edgecolor="black",
                               alpha=0.55, zorder=2, label=f"Obstáculo {k}"))


if __name__ == "__main__":
    main()
