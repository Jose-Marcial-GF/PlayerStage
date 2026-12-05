import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from common import ALGORITHMS, COLORS

# Configuraciones de las figuras a dibujar
MARKERS = ("o", "s")                    # VFH círculo, ND cuadrado
# Imagen: {métrica: título}. Cada métrica es un panel
FIGURES = {"2_eficiencia": {"time": "Tiempo (s)", "path_length": "Longitud (m)"},
           "3_maniobra": {"smoothness_mean": "Suavidad (0–1)",
                          "sharp_turns_time": "Tiempo en giros bruscos (s)"}}


def save_decision_plots(runs, folder):
    folder.mkdir(parents=True, exist_ok=True)
    order = pd.Categorical(runs["algoritmo"].str.upper(), [a.upper() for a in ALGORITHMS])

    # Calcular el número de veces que se llega al objetivo (tabla)
    plot_arrivals(runs.assign(algoritmo=order), ["mapa"], ["sensor", "algoritmo"],
                  "1. ¿Llega al objetivo? (llegadas / pruebas)", folder / "1_llegadas.png")

    # Dibujar las figuras (eficiencia + maniobra)
    maps = sorted(runs["mapa"].unique())
    for sensor, group in runs.groupby("sensor"):
        for name, metrics in FIGURES.items():
            plot_runs(group, maps, metrics, folder / f"{name}_{sensor}.png")


def plot_arrivals(runs, rows, columns, title, path):
    # Mapa de calor con las llegadas de cada combinación de filas y columnas
    near, total = count_arrivals(runs, rows, columns)

    # La figura crece con el número de filas y columnas
    fig, ax = plt.subplots(figsize=(5 + 0.9 * len(near.columns), 1.8 + 0.4 * len(near)))
    draw_heatmap(ax, near, total)
    ax.set_title(title)
    save(fig, path)


def count_arrivals(runs, rows, columns):
    # Cuenta pruebas totales y número de pruebas que llegaron al objetivo
    counts = runs.groupby(rows + columns, observed=True)["llega_objetivo"].agg(["sum", "size"])
    return counts["sum"].unstack(columns), counts["size"].unstack(columns)


def draw_heatmap(ax, near, total):
    # Colorea la celda según su proporción de llegadas
    rates = (near / total).to_numpy(float)
    ax.imshow(rates, cmap=LinearSegmentedColormap.from_list("llegadas", ["#f0efec", "#86b6ef"]),
              vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(near.columns)),
                  [label if isinstance(label, str) else "\n".join(label) for label in near.columns])
    ax.set_yticks(range(len(near)), near.index)

    # Escribir llegadas/pruebas en cada celda del mapa de calor
    for (i, j), rate in np.ndenumerate(rates):
        text = "sin pruebas" if np.isnan(rate) else f"{near.iat[i, j]:.0f}/{total.iat[i, j]:.0f}"
        ax.text(j, i, text, ha="center", va="center", fontsize=9)


def plot_runs(runs, maps, metrics, path):
    # Solo pruebas que han llegado al objetivo
    cells = group_arrived(runs, maps)

    # Dibujar las gráficas indicadas por metrics
    fig, axes = plt.subplots(len(metrics), 1, sharex=True, squeeze=False,
                             figsize=(max(8, 1.3 * len(maps)), 3 * len(metrics) + 1))
    for ax, (metric, title) in zip(axes[:, 0], metrics.items()):
        plot_metric(ax, metric, title, maps, cells)

    label_maps(axes[-1, 0], maps, cells)
    add_legend(fig)
    save(fig, path)


def group_arrived(runs, maps):
    # Filtra las pruebas para solo considerar las que llegan al objetivo
    arrived = runs[runs["llega_objetivo"]]
    return {(m, a): arrived[(arrived["mapa"] == m) & (arrived["algoritmo"] == a)]
            for m in maps for a in ALGORITHMS}


def plot_metric(ax, metric, title, maps, cells):
    # Dibuja los puntos de 1 panel para la métrica indicada
    for (map_name, algorithm), cell in cells.items():
        values, k = cell[metric].dropna(), ALGORITHMS.index(algorithm)
        if len(values):
            # VFH a la izquierda (-0.18) y ND a la derecha (+0.18)
            plot_points(ax, maps.index(map_name) + (-0.18, 0.18)[k], values, k)
    ax.set_title(title, fontsize=10)
    ax.grid(axis="y", alpha=0.2)


def plot_points(ax, x, values, k):
    # 1 punto por prueba
    ax.scatter(x + np.linspace(-0.08, 0.08, len(values)), values,
               color=COLORS[k], marker=MARKERS[k], s=24, alpha=0.7)


def label_maps(ax, maps, cells):
    # Escribe en el eje x en nombre de cada mapa y cuantas pruebas llegan de cada algoritmo
    labels = [f"{m}\nn=" + "/".join(str(len(cells[m, a])) for a in ALGORITHMS) for m in maps]
    ax.set_xticks(range(len(maps)), labels)
    ax.set_xlim(-0.5, len(maps) - 0.5)


def add_legend(fig):
    # 1 sola leyenda para toda la figura
    handles = [plt.Line2D([], [], color=c, marker=m, linestyle="") for c, m in zip(COLORS, MARKERS)]
    fig.legend(handles, [a.upper() for a in ALGORITHMS], loc="upper right")


def save(fig, path):
    # Ajustar, guardar y cerrar (para no acumular figuras en memoria)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
