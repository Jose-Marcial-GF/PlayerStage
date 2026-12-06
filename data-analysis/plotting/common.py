import sys, json
from pathlib import Path
import numpy as np

sys.path.append(str(Path(__file__).resolve().parents[1]))
from log_parser import parse_log, parse_result, T
from metrics import trim_run

# Sensores y algoritmos declarados
SENSORS = {"laser": "Láser", "sonar": "Sonar"}
PLOT_SENSORS = ("laser",)              # Sensores de las gráficas de la comparativa
ALGORITHMS = ("vfh", "nd")
MAX_LOGS = 2

COLORS = ("#2a78d6", "#eb6834")         # VFH azul, ND naranja
NEAR_GOAL = 0.5                             # Distancia máxima al objetivo para considerar que ha llegado

METRICS = {"final_goal_distance": "Distancia final al objetivo (m)",
           "time": "Tiempo (s)",
           "path_length": "Longitud (m)",
           "stops": "Paradas (nº)",
           "stall_collisions": "Eventos STALL (nº)",
           "smoothness_mean": "Suavidad media (0–1)",
           "smoothness_worst": "Peor suavidad (0–1)",
           "sharp_turns": "Giros bruscos (nº)",
           "sharp_turns_time": "Tiempo en giros bruscos (s)",
           "spot_turns": "Giros sobre el sitio (nº)",
           "spot_turns_time": "Tiempo en giros sobre el sitio (s)"}


def load_goals(path):
    # Carga el CSV con los objetivos de cada mapa
    with open(path, encoding="utf-8-sig") as file:
        lines = [line.split(",", 1) for line in file if line.strip()]
    return {Path(name).stem: tuple(json.loads(goal)[:2]) for name, goal in lines}


def find_logs(folder, sensors=PLOT_SENSORS):
    # Encuentra los logs de los sensores indicados
    for path in sorted(folder.glob("*/*.log")):
        map_name, algorithm, sensor = path.stem.split("_")[:3]
        if sensor in sensors:
            yield path, {"mapa": map_name, "algoritmo": algorithm, "sensor": sensor}


def load_logs(paths, loader, usage):
    # Carga los logs indicados
    if not 1 <= len(paths) <= MAX_LOGS:
        sys.exit(usage)
    return {Path(path).stem: loader(path) for path in paths}


def load_run(path):
    # Recortar trayectoria a tramo en movimiento
    pose, sensors, geometry = parse_log(path)

    # Cortar donde el algoritmo ya ha terminado (sin los 6 s de STOP o los 120 s de TIME_OUT)
    result = parse_result(path)
    if result:
        pose = pose[pose[:, T] <= result["end_time"]]
    run = trim_run(pose)
    if run is None:
        if not result or not len(pose):
            sys.exit(f"El robot no se mueve en {path}")
        print(f"El robot no avanza nada antes del final ({result['reason']}) en {Path(path).name}")
        run = pose[-1:]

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
