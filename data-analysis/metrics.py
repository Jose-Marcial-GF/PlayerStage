import sys
import numpy as np

from log_parser import parse_log, parse_result, T, X, Y, VX, VYAW, STALL

# Mínima velocidad lineal y angular comandables
MIN_V, MIN_W = 0.01, 0.01

# Umbrales de giro
SUBSTANTIAL_TURN, MAX_SHARP_TURN_RADIUS = 0.1, 0.2

# Distancia a un obstáculo cercano
NEAR_OBS_DISTANCE = 0.2


STATS = {"mean": np.mean, "std": np.std, "var": np.var, "max": np.max, "min": np.min}

def stats(name, values):
    return {f"{name}_{k}": float(f(values)) if len(values) else np.nan for k, f in STATS.items()}



def compute_metrics(path, goal):
    # Obtener datos del log y recortar análisis a trayectoria (movimiento)
    pose, sensors, _ = parse_log(path)
    run = trim_run(pose)

    if run is None:
        return None

    # Métricas de la trayectoria
    return {**goal_metrics(pose, goal, parse_result(path)),
            **travel_metrics(run),
            **smoothness_metrics(run),
            **turn_metrics(run),
            **velocity_metrics(run),
            **obstacle_metrics(sensors, run)}


def goal_metrics(pose, goal, result):
    # Distancia entre la posición final y el objetivo
    odometry = float(np.linalg.norm(pose[-1, [X, Y]] - goal))
    return {"final_goal_distance": (result or {}).get("real_distance", odometry),
            "odometry_goal_distance": odometry}


def travel_metrics(run):
    # Incrementos de posición entre lecturas
    steps = np.diff(run[:, [X, Y]], axis=0)
    return {
            "time": float(run[-1, T] - run[0, T]),                      # Tiempo total
            "path_length": float(np.linalg.norm(steps, axis=1).sum()),  # Longitud del camino recorrido
            "stops": count_events(~is_moving(run)),                     # Número de paradas
            "stall_collisions": count_events(run[:, STALL] == 1)        # Número de colisiones
            }


def smoothness_metrics(run):
    # Calcular los ángulos entre cada par de segmentos
    angles = segment_angles(run[:, [X, Y]])
    
    # Estadísticas sobre los ángulos calculados
    summary = stats("smoothness", angles)
    return {"smoothness_mean": summary["smoothness_mean"],
            "smoothness_worst": summary["smoothness_min"]}


def turn_metrics(run):
    # Velocidades lineales y angulares absolutas e incremento de tiempo en cada segmento
    v, w, dt = np.abs(run[:, VX]), np.abs(run[:, VYAW]), np.diff(run[:, T])

    # Giros bruscos (velocidad angular alta + velocidad lineal baja o nula)
    return {**event_metrics("sharp_turns", (w > SUBSTANTIAL_TURN) & (v < MAX_SHARP_TURN_RADIUS * w), dt),
            **event_metrics("spot_turns", (w > SUBSTANTIAL_TURN) & (v <= MIN_V), dt)}


def velocity_metrics(run):
    # Velocidades lineales y angulares e incrementos de tiempo en cada segmento
    v, w, dt = run[:, VX], run[:, VYAW], np.diff(run[:, T])
    return {**stats("linear_velocity", v),
            **stats("angular_velocity", w),
            **stats("linear_acceleration", np.diff(v) / dt),
            **stats("angular_acceleration", np.diff(w) / dt)}


def obstacle_metrics(sensors, run):
    results = {}
    for name, scans in sensors.items():
        if not len(scans):
            continue 

        # Por cada lectura del sensor, obtener la distancia al obstáculo más cercano
        closest = closest_readings(scans, run[0, T], run[-1, T])

        # Añadir estadísticas de cercanía a obstáculos
        results.update(stats(f"{name}_distance", closest[np.isfinite(closest)]))
        results.update({f"{name}_near": count_events(closest < NEAR_OBS_DISTANCE)})
    
    return results


def trim_run(pose):
    # Si el robot no se mueve, no tiene sentido calcular métricas
    moving = is_moving(pose)
    if not moving.any():
        return None

    # Encontrar el primer True (inicio del movimiento)
    start = np.argmax(moving)
    # Encontrar el último True (fin del movimiento)
    end = len(moving) - 1 - np.argmax(moving[::-1])

    return pose[start:end + 1]


def count_events(condition):
    values = condition.astype(int)
    changes = np.diff(values, prepend=0)     # Diferencia entre cada valor y el anterior (+-1 = cambios)
    return int(np.sum(changes == 1))         # Contar False -> True


def is_moving(pose):
    # Si no existen velocidades superiores a MIN_V o MIN_W, el robot no se ha movido
    return (np.abs(pose[:, VX]) > MIN_V) | (np.abs(pose[:, VYAW]) > MIN_W)


def segment_angles(points):
    dx, dy = np.diff(points, axis=0).T      # Incrementos en x e y para cada segmento
    turns = np.diff(np.arctan2(dy, dx))     # Desvíos en la trayectoria
    alpha = turns % (2 * np.pi)             # Convertir ángulo [-2pi, 2pi] -> [0, 2pi]
    return np.abs(alpha - np.pi) / np.pi    # Ángulo normalizado (0 = media vuelta, 1 = recto)


def event_metrics(name, condition, dt):
    # Cuenta el número de veces que ocurre una condición, y el tiempo total en que se cumple
    return {name: count_events(condition),
            f"{name}_time": float(dt[condition[:-1]].sum())}


def closest_readings(scans, start_time, end_time):
    times, ranges = scans[:, 0], scans[:, 1:]
    ranges = ranges[(times >= start_time) & (times <= end_time)]

    # Obstáculo más cercano (mínima distancia) durante el movimiento
    return np.where(np.isnan(ranges), np.inf, ranges).min(axis=1)
