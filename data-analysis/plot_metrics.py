"""Uso: python plot_time.py <log1> [<log2>]"""

import sys
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

from log_parser import parse_log, T, VX, VYAW
from metrics import trim_run, closest_readings, MIN_W, NEAR_OBS_DISTANCE

STYLES = [("#2a78d6", "-"), ("#eb6834", "--")]
SENSORS = ("laser", "sonar")
PANELS = {"v": "v (m/s)", "w": "ω (rad/s)", "av": "a lineal (m/s²)",
          "aw": "a angular (rad/s²)", "distance": "obstáculo más cercano (m)"}
MOTION_PANELS = ("v", "w", "av", "aw")


# Umbrales de las métricas que se dibujan en cada panel
THRESHOLDS = {"w": (MIN_W, -MIN_W), "distance": (NEAR_OBS_DISTANCE,)}


def load_runs(paths):
    # Carga los datos de los logs
    if not 1 <= len(paths) <= len(STYLES):
        sys.exit("Uso: python plot_time.py <log1> [<log2>]")
    return {Path(path).stem: load_run(path) for path in paths}


def plot_motion(runs):
    # Gráficas de velocidades y aceleraciones
    fig, axes = plt.subplots(2, 2, sharex=True, figsize=(12, 7))
    for ax, key in zip(axes.flat, MOTION_PANELS):
        plot_panel(ax, key, runs)
    return finish_figure(fig, axes[-1])


def plot_distance(runs):
    # Gráfica de la distancia al obstáculo más cercano
    fig, ax = plt.subplots(figsize=(12, 4))
    plot_panel(ax, "distance", runs)
    return finish_figure(fig, [ax])


def load_run(path):
    # Obtiene la trayectoria del log recortada (movimiento)
    pose, sensors, _ = parse_log(path)
    run = trim_run(pose)
    if run is None:
        sys.exit(f"El robot no se mueve en {path}")

    # Calcula los datos para alimentar las gráficas (v, w, aceleraciones y distancia en cada instante de tiempo)
    start, end = run[0, T], run[-1, T]
    time = run[:, T] - start
    v, w, dt = run[:, VX], run[:, VYAW], np.diff(time)

    series = {"v": (time, v),
              "w": (time, w),
              "av": (time[1:], np.diff(v) / dt),
              "aw": (time[1:], np.diff(w) / dt),
              "distance": obstacle_series(choose_sensor(sensors), start, end)}
    return run, series


def obstacle_series(scans, start, end):
    # Cálculo de distancia a obstáculo más cercano en cada instante de tiempo
    times = scans[:, 0]
    times = times[(times >= start) & (times <= end)]
    closest = closest_readings(scans, start, end)
    closest[np.isinf(closest)] = np.nan             # Lecturas sin obstáculos = infinito
    return times - start, closest


def choose_sensor(sensors):
    # Devuelve los datos del sensor disponible
    for name in SENSORS:
        if len(sensors[name]):
            return sensors[name]
    sys.exit("El log no tiene datos de sensores")


def plot_panel(ax, key, runs):
    # Dibuja una figura
    for (name, (_, series)), (color, line) in zip(runs.items(), STYLES):
        times, values = series[key]
        ax.plot(times, values, color=color, linestyle=line, linewidth=1.5, label=name)

    for threshold in THRESHOLDS.get(key, ()):
        ax.axhline(threshold, color="gray", linestyle=":", linewidth=1)

    ax.set_title(PANELS[key], loc="left", fontsize=10)
    ax.grid(alpha=0.3)


def finish_figure(fig, bottom_axes):
    # Completa la figura con leyenda y etiquetas de ejes
    fig.axes[0].legend()
    for ax in bottom_axes:
        ax.set_xlabel("tiempo (s)")
    fig.tight_layout()
    return fig


if __name__ == "__main__":
    runs = load_runs(sys.argv[1:])
    plot_motion(runs).savefig("comparison_motion.png", dpi=150)
    plot_distance(runs).savefig("comparison_distance.png", dpi=150)
    plt.show()
