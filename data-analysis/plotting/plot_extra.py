"""Uso: python plot_extra.py <log>"""

import sys
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.ticker import MaxNLocator
from matplotlib.widgets import RangeSlider

sys.path.append(str(Path(__file__).resolve().parents[1]))    # Carpeta de log_parser y metrics

from common import load_run
from log_parser import T, X, Y, YAW, VX

# Margen sobre las gráficas
FLOOR_MARGIN = 0.7

CELL_SIZE = 0.2                         # Tamaño de la celda del suelo para dibujar los obstáculos
MIN_HITS = 2                            # Número mínimo de detecciones para dibujar un bloque

# Leyenda de color para el ángulo del obstáculo
ANGLE_CMAP = LinearSegmentedColormap.from_list("angle", ["#69c36b", "#5b8fe8", "#e8706a"]).with_extremes(under="#b5b4b0", over="#b5b4b0")
ANGLE_NORM = Normalize(-90, 90)


def load(path):
    # Obtener los datos de la trayectoria
    data = load_run(path)
    run, times, ranges = data["pose"], data["times"], data["ranges"]

    if data["geometry"] is None:
        sys.exit(f"{path} no tiene la geometría del sonar")
    angles, positions = data["geometry"]

    # Pose correspondiente a cada medida del sensor
    x, y, v = [np.interp(times, run[:, T], run[:, column]) for column in (X, Y, VX)]
    yaw = np.interp(times, run[:, T], np.unwrap(run[:, YAW]))

    # Ángulo del obstáculo más cercano
    closest = np.argmin(np.nan_to_num(ranges, nan=np.inf), axis=1)
    angle = np.round((np.degrees(angles[closest]) + 180) % 360 - 180)

    t = times - run[0, T]
    obstacles = locate_obstacles(t, x, y, yaw, ranges, angles, positions)
    
    return {"t": t, "x": x, "y": y, "v": v, "distance": data["distance"], "angle": angle,
            "obstacles": obstacles}


def explore(name, data):
    # Mapa a la izquierda, velocidad a la derecha
    limits = compute_limits(data)
    figure, axes = plt.subplots(1, 2, figsize=(14, 6.5), subplot_kw={"projection": "3d"})
    figure.subplots_adjust(left=0.05, right=0.93, bottom=0.1, top=0.9, wspace=0.25, hspace=0.4)

    # Leyendas por cada gráfica
    figure.colorbar(ScalarMappable(Normalize(0, limits["distance"])), ax=axes[0],
                    label="distancia (m)", shrink=0.5, pad=0.1)
    bar = figure.colorbar(ScalarMappable(ANGLE_NORM, ANGLE_CMAP), ax=axes[1],
                          label="ángulo del obstáculo", shrink=0.5, pad=0.12)
    bar.set_ticks([-90, -45, 0, 45, 90], labels=["-90° der.", "-45°", "0° frente", "45°", "90° izq."])

    # Añadir el slider y dibujar el recorrido
    slider = add_interval_slider(figure, axes, name, data, limits)
    draw_interval(axes, name, data, limits, 0, limits["duration"])
    return figure, slider


def locate_obstacles(t, x, y, yaw, ranges, angles, positions):
    # Ubicar coordenadas de obstáculos
    detections = []
    for distance, angle, (offset_x, offset_y) in zip(ranges.T, angles, positions):    # Un haz cada vez
        # Posición del sensor en el mapa
        sensor_x = x + offset_x * np.cos(yaw) - offset_y * np.sin(yaw)
        sensor_y = y + offset_x * np.sin(yaw) + offset_y * np.cos(yaw)

        # Posición del obstáculo en el mapa
        obstacle_x = sensor_x + distance * np.cos(yaw + angle)
        obstacle_y = sensor_y + distance * np.sin(yaw + angle)

        # Descartar las lecturas sin obstáculo
        detections.append(np.column_stack([obstacle_x, obstacle_y, t])[np.isfinite(distance)])
    return np.vstack(detections)


def compute_limits(data):
    # Límites fijos de los ejes (evitar reescalados por el slider)
    t, x, y, v, distance, obstacles = [data[key] for key in ("t", "x", "y", "v", "distance", "obstacles")]
    return {"x": with_margin(x, obstacles[:, 0]), "y": with_margin(y, obstacles[:, 1]),
            "v": (min(0, v.min()), v.max() * 1.1), "distance": np.nanmax(distance), "duration": t.max()}


def with_margin(path, obstacles):
    # Añade márgenes a los límites de las gráficas
    values = np.concatenate([path, obstacles])
    return values.min() - FLOOR_MARGIN, values.max() + FLOOR_MARGIN


def add_interval_slider(figure, axes, name, data, limits):
    # Redibujar las gráficas solo al soltar el ratón para evitar tirones
    photo, shown = None, (0, limits["duration"])

    # Crear el deslizador debajo de las gráficas
    area = figure.add_axes((0.2, 0.03, 0.6, 0.025))
    slider = RangeSlider(area, "intervalo (s)", *shown, valinit=shown)
    slider.drawon = False
    area.set_animated(True)

    def take_photo(_):
        # Guardar snapshot de la figura para mantener su estado mientras se arrastra
        nonlocal photo
        if not figure.canvas.is_saving():
            photo = figure.canvas.copy_from_bbox(figure.bbox)
            figure.draw_artist(area)

    def drag(_):
        # No actualizar las gráficas mientras se arrastra
        if photo is not None:
            figure.canvas.restore_region(photo)
            figure.draw_artist(area)
            figure.canvas.blit(figure.bbox)

    def release(_):
        # Al soltar, redibujar las gráficas si el intervalo ha cambiado
        nonlocal shown
        start, end = slider.val
        if (start, end) != shown and start < end:
            shown = (start, end)
            draw_interval(axes, name, data, limits, start, end)

    # Conectar los eventos
    figure.canvas.mpl_connect("draw_event", take_photo)
    figure.canvas.mpl_connect("button_release_event", release)
    slider.on_changed(drag)
    return slider


def draw_interval(axes, name, data, limits, start, end):
    # Redibujar las gráficas tras soltar el ratón
    for ax, draw, title in zip(axes, (draw_map, draw_speed), ("Space-Time Cube", "Velocidad según la distancia a los obstáculos")):
        ax.clear()
        draw(ax, data, start, end, limits)
        ax.set(zlim=(start, end), zlabel="t (s)", title=f"{name} - {title}")

    figure = axes[0].figure
    figure.canvas.draw_idle()


def draw_map(ax, data, start, end, limits):
    # Dibujo del space-time cube, con la trayectoria, los obstáculos y sus proyecciones en el suelo
    t, x, y, _, distance, _ = select_interval(data, start, end)
    ax.scatter(x, y, t, c=distance, vmin=0, vmax=limits["distance"], s=14, depthshade=False, zorder=3)
    ax.plot(x, y, np.full(len(t), start), "--", color="black", zorder=2)
    draw_obstacles(ax, data["obstacles"], start, end)

    # Ajustar ejes y proporciones
    ax.set(xlim=limits["x"], ylim=limits["y"], xlabel="x (m)", ylabel="y (m)")
    width, depth = np.ptp(limits["x"]), np.ptp(limits["y"])
    ax.set_box_aspect((width, depth, 0.7 * max(width, depth)), zoom=0.85)
    ax.yaxis.set_major_locator(MaxNLocator(4))
    ax.computed_zorder = False 


def draw_speed(ax, data, start, end, limits):
    # Dibujo de la velocidad frente a la distancia (color = ángulo del obstáculo) y su proyección en el suelo
    t, _, _, v, distance, angle = select_interval(data, start, end)
    colors = {"c": angle, "cmap": ANGLE_CMAP, "norm": ANGLE_NORM, "depthshade": False}
    ax.scatter(distance, v, t, s=18, **colors)
    ax.scatter(distance, v, np.full(len(t), start), s=8, alpha=0.1, **colors)

    # Ajustar ejes y proporciones
    ax.set(xlim=(0, limits["distance"] * 1.05), ylim=limits["v"], xlabel="distancia (m)", ylabel="v (m/s)")
    ax.set_box_aspect(None, zoom=0.85)
    ax.tick_params(axis="y", labelsize=8)


def select_interval(data, start, end):
    # Datos de la trayectoria dentro del intervalo seleccionado por el slider
    visible = (data["t"] >= start) & (data["t"] <= end)
    return [data[key][visible] for key in ("t", "x", "y", "v", "distance", "angle")]


def draw_obstacles(ax, obstacles, start, end):
    # Celdas ocupadas por obstáculos
    cells = occupied_cells(obstacles[(obstacles[:, 2] >= start) & (obstacles[:, 2] <= end)])

    # Dibuja 1 bloque por celda, altura = último instante en que se detectó
    if len(cells):
        x, y, last_seen = cells.T
        ax.bar3d(x, y, start, CELL_SIZE, CELL_SIZE, last_seen - start,
                 color="#b5b4b0", alpha=0.6, linewidth=0, zorder=1)


def occupied_cells(obstacles):
    # Contar los obstáculos detectados y el último instante en que se detectaron
    # Muestreados en bloques de CELL_SIZE x CELL_SIZE (gráfico)
    count, last_seen = {}, {}
    for x, y, time in obstacles:
        cell = (x // CELL_SIZE, y // CELL_SIZE)
        count[cell] = count.get(cell, 0) + 1
        last_seen[cell] = max(time, last_seen.get(cell, 0))

    return np.array([(column * CELL_SIZE, row * CELL_SIZE, last_seen[column, row])
                     for column, row in count if count[column, row] >= MIN_HITS])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    figure, slider = explore(Path(path).stem, load(path))
    plt.show()
