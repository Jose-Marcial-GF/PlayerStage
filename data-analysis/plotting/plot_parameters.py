"""Llegadas al objetivo de cada configuración en cada mapa, para elegir parámetros.

Uso: python plot_parameters.py <runs.csv> <salida>

  runs.csv   tabla runs_vfh.csv o runs_nd.csv que genera frame_params.py
  salida     carpeta donde guardar una imagen por sensor (y ruido)
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from common import SENSORS
from algorithm_comparison.plot_decision import plot_arrivals


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    source, output = map(Path, sys.argv[1:])
    runs = pd.read_csv(source, sep=";", decimal=",", encoding="utf-8-sig", dtype={"valor": str})
    algorithm = source.stem.removeprefix("runs_")

    # 1 fila de la gráfica por fila del CSV de parámetros
    runs["configuracion"] = [f"{row:>2}. {parameter} = {value}"
                             for row, parameter, value in zip(runs["fila"], runs["parametro"], runs["valor"])]

    plt.switch_backend("Agg")
    output.mkdir(parents=True, exist_ok=True)

    # Medir número de llegadas al objetivo por cada prueba
    for (sensor, noise), group in runs.groupby(["sensor", "ruido"]):
        title = f"{algorithm.upper()} - {SENSORS[sensor]}{' - con ruido' if noise else ''}: llegadas al objetivo"
        plot_arrivals(group, ["configuracion"], ["mapa"], title,
                      output / f"llegadas_{algorithm}_{sensor}{'_ruido' if noise else ''}.png")
    print(f"Gráficas guardadas en {output.resolve()}")


if __name__ == "__main__":
    main()
