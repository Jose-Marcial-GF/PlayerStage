import sys
from pathlib import Path
import numpy as np

from log_parser import parse_log, T
from metrics import trim_run

SENSORS = ("laser", "sonar")            # Sensores a utilizar en orden de preferencia
MAX_LOGS = 2


def load_logs(paths, loader, usage):
    # Carga los logs indicados
    if not 1 <= len(paths) <= MAX_LOGS:
        sys.exit(usage)
    return {Path(path).stem: loader(path) for path in paths}


def load_run(path):
    # Recortar trayectoria a tramo en movimiento
    pose, sensors, geometry = parse_log(path)
    run = trim_run(pose)
    if run is None:
        sys.exit(f"El robot no se mueve en {path}")

    # Datos del sensor
    sensor = choose_sensor(sensors, path)
    scans = sensors[sensor]
    start, end = run[0, T], run[-1, T]

    scans = scans[(scans[:, 0] >= start) & (scans[:, 0] <= end)]
    times, ranges = scans[:, 0], scans[:, 1:]

    return {"pose": run,
            "sensor": sensor,
            "times": times,
            "ranges": ranges,
            "distance": np.fmin.reduce(ranges, axis=1),    # Obstáculo más cercano (NaN si no hay)
            "geometry": geometry.get(sensor)}


def choose_sensor(sensors, path):
    # Nombre del primer sensor con datos
    for name in SENSORS:
        if len(sensors[name]):
            return name
    sys.exit(f"{path} no tiene datos de láser ni de sonar")
