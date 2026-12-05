"""Gráficas de VFH y ND.

Uso: python plot_metrics.py <log1> [<log2>]                     (comparativa 1/2 logs)
     python plot_metrics.py <logs> <objetivos.csv> <salida>     (comparativa muchos logs)
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

sys.path.append(str(Path(__file__).resolve().parents[1]))    # Carpeta de common

from common import COLORS, NEAR_GOAL, find_logs, load_goals, load_logs, load_run    # Antes que log_parser
from log_parser import T, VX, VYAW
from metrics import MIN_W, NEAR_OBS_DISTANCE, compute_metrics
from plot_decision import save_decision_plots
from plot_trajectories import save_trajectories

PANELS = {"v": "v (m/s)", "w": "ω (rad/s)", "av": "a lineal (m/s²)",
          "aw": "a angular (rad/s²)", "distance": "obstáculo más cercano (m)"}
MOTION_PANELS = ("v", "w", "av", "aw")

# Umbrales de las métricas que se dibujan en cada panel
THRESHOLDS = {"w": (MIN_W, -MIN_W), "distance": (NEAR_OBS_DISTANCE,)}


def main():
    if len(sys.argv) == 4:
        # Todos los logs
        compare_logs(*map(Path, sys.argv[1:]))
    else:
        # Comparativa de velocidades/aceleraciones/distancias a lo largo del tiempo
        plot_time_series(sys.argv[1:])


def compare_logs(logs, goals_path, output):
    # Obtiene todos los logs pasados por parámetro
    goals = load_goals(goals_path)
    runs = collect_runs(logs, goals)

    # Genera las gráficas sobre esos logs
    plt.switch_backend("Agg")
    save_decision_plots(runs, output)
    save_trajectories(logs, goals, output / "trajectories")
    print(f"{len(runs)} logs analizados. Gráficas en {output.resolve()}")


def collect_runs(folder, goals):
    # Encuentra todas las ejecuciones en la carpeta indicada
    rows = []
    for path, info in find_logs(folder):
        if info["mapa"] not in goals:
            sys.exit(f"Mapa sin objetivo: {info['mapa']}")

        # Computa métricas sobre cada ejecución
        values = compute_metrics(path, goals[info["mapa"]])

        # Añade columna de "llegada al objetivo" 
        arrived = values is not None and values["final_goal_distance"] <= NEAR_GOAL
        rows.append({**info, **(values or {}), "llega_objetivo": arrived})

    if not any("time" in row for row in rows):
        sys.exit(f"No hay logs con movimiento en {folder}")
    return pd.DataFrame(rows)


def plot_time_series(paths):
    # Computa las métricas de velocidades, aceleraciones y distancia a los obstáculos en función del tiempo
    runs = load_logs(paths, load_series, __doc__)
    plot_figure(runs, MOTION_PANELS, 2, 2, (12, 7)).savefig("comparison_motion.png", dpi=150)
    plot_figure(runs, ["distance"], 1, 1, (12, 4)).savefig("comparison_distance.png", dpi=150)
    plt.show()


def load_series(path):
    # Datos de cada gráfica
    data = load_run(path)
    run = data["pose"]
    start = run[0, T]
    time = run[:, T] - start
    v, w, dt = run[:, VX], run[:, VYAW], np.diff(time)

    return {"v": (time, v),
            "w": (time, w),
            "av": (time[1:], np.diff(v) / dt),
            "aw": (time[1:], np.diff(w) / dt),
            "distance": (data["times"] - start, data["distance"])}


def plot_figure(runs, keys, rows, columns, size):
    # Figura con distintos paneles (keys)
    fig, axes = plt.subplots(rows, columns, sharex=True, squeeze=False, figsize=size)
    for ax, key in zip(axes.flat, keys):
        plot_panel(ax, key, runs)
    axes[0, 0].legend()
    for ax in axes[-1]:
        ax.set_xlabel("tiempo (s)")
    fig.tight_layout()
    return fig


def plot_panel(ax, key, runs):
    # Dibuja 1 panel
    for (name, series), color, line in zip(runs.items(), COLORS, ("-", "--")):
        times, values = series[key]
        ax.plot(times, values, color=color, linestyle=line, linewidth=1.5, label=name)

    for threshold in THRESHOLDS.get(key, ()):
        ax.axhline(threshold, color="gray", linestyle=":", linewidth=1)

    ax.set_title(PANELS[key], loc="left", fontsize=10)
    ax.grid(alpha=0.3)


if __name__ == "__main__":
    main()
