"""Uso: python plot_metrics.py <log1> [<log2>]"""

import sys
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

sys.path.append(str(Path(__file__).resolve().parents[1]))    # Carpeta de log_parser y metrics

from common import load_logs, load_run
from log_parser import T, VX, VYAW
from metrics import MIN_W, NEAR_OBS_DISTANCE

STYLES = [("#2a78d6", "-"), ("#eb6834", "--")]
PANELS = {"v": "v (m/s)", "w": "ω (rad/s)", "av": "a lineal (m/s²)",
          "aw": "a angular (rad/s²)", "distance": "obstáculo más cercano (m)"}
MOTION_PANELS = ("v", "w", "av", "aw")


# Umbrales de las métricas que se dibujan en cada panel
THRESHOLDS = {"w": (MIN_W, -MIN_W), "distance": (NEAR_OBS_DISTANCE,)}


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
    for (name, series), (color, line) in zip(runs.items(), STYLES):
        times, values = series[key]
        ax.plot(times, values, color=color, linestyle=line, linewidth=1.5, label=name)

    for threshold in THRESHOLDS.get(key, ()):
        ax.axhline(threshold, color="gray", linestyle=":", linewidth=1)

    ax.set_title(PANELS[key], loc="left", fontsize=10)
    ax.grid(alpha=0.3)


if __name__ == "__main__":
    runs = load_logs(sys.argv[1:], load_series, __doc__)
    plot_figure(runs, MOTION_PANELS, 2, 2, (12, 7)).savefig("comparison_motion.png", dpi=150)
    plot_figure(runs, ["distance"], 1, 1, (12, 4)).savefig("comparison_distance.png", dpi=150)
    plt.show()