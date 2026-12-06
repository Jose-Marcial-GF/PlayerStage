import sys
import numpy as np

# Columnas del array de pose
T, X, Y, YAW, VX, VY, VYAW, STALL = range(8)

# Campos de una línea del log
TIME, INTERFACE, INDEX, TYPE, SUBTYPE = 0, 3, 4, 5, 6
PAYLOAD = 7                               # primer campo después de la cabecera
DATA_MESSAGE = ["001", "001"]             # tipo y subtipo del mensaje
SONAR_GEOMETRY = ["004", "001"]           # tipo y subtipo de la geometría del sonar
POSE_VALUES = 7                           # x, y, yaw, vx, vy, vyaw, stall

# Sensores (campos antes del contador, valores por lectura)
SENSORS = {
    "sonar": (0, 1),                      # count, [ranges,...]
    "laser": (5, 2),                      # id, min, max, res, max_range, count, [(range, intensity),...]
}

# Geometría de los sensores (obtenida de los logs cuando está disponible)
LASER_MIN_ANGLE, LASER_RESOLUTION, LASER_MAX_RANGE = PAYLOAD + 1, PAYLOAD + 3, PAYLOAD + 4
SONAR_MAX_RANGE = 5.0


def parse_sensor(log_line, name):
    # Punteros a los datos según el tipo de sensor
    skip, step = SENSORS[name]
    n_readings_idx = PAYLOAD + skip
    first = n_readings_idx + 1

    # None si la línea está incompleta
    if len(log_line) < first or len(log_line) != first + step * int(log_line[n_readings_idx]):
        return None

    # Extraer información del sensor
    ranges = np.array(log_line[first::step], float)
    max_range, angles = SONAR_MAX_RANGE, None

    # Completar información con los datos del láser si está disponible
    if name == "laser":
        max_range = float(log_line[LASER_MAX_RANGE])
        angles = float(log_line[LASER_MIN_ANGLE]) + np.arange(len(ranges)) * float(log_line[LASER_RESOLUTION])

    ranges[ranges >= max_range] = np.nan    # Corregir lecturas fuera de rango (sin obstáculos)
    return ranges, angles


def parse_log(path):
    pose = []
    sensors = {name: [] for name in SENSORS}
    geometry = {}

    with open(path) as log:
        for line in log:
            log_line = line.split()

            # Comentarios y líneas incompletas
            if len(log_line) < PAYLOAD or log_line[TIME].startswith("#"):
                continue

            name = log_line[INTERFACE]

            # Geometría del sonar
            if name == "sonar" and log_line[TYPE:SUBTYPE + 1] == SONAR_GEOMETRY:
                table = np.array(log_line[PAYLOAD + 1:], float).reshape(-1, 3)
                geometry[name] = table[:, 2], table[:, :2]

            # Además de geometría, solo interesan mensajes de datos (001 001)
            if log_line[TYPE:SUBTYPE + 1] != DATA_MESSAGE:
                continue

            # Añadir línea de pose (solo position2d:0 - robot)
            if name == "position2d" and int(log_line[INDEX]) == 0 and len(log_line) == PAYLOAD + POSE_VALUES:
                pose.append([log_line[TIME]] + log_line[PAYLOAD:PAYLOAD + POSE_VALUES])

            # Añadir línea de medidas de sensor
            elif name in SENSORS and (scan := parse_sensor(log_line, name)):
                ranges, angles = scan
                sensors[name].append(np.r_[float(log_line[TIME]), ranges])
                if angles is not None:
                    geometry[name] = angles, np.zeros((len(angles), 2))    # Láser en el centro del robot

    return np.array(pose, float), {n: np.array(rows) for n, rows in sensors.items()}, geometry


def parse_obstacles(path):
    # Trayectorias de obstáculos móviles
    tracks = {}
    with open(path) as log:
        for line in log:
            log_line = line.split()
            # Líneas completas, de datos, con position2d:[idx > 0]
            if (len(log_line) == PAYLOAD + POSE_VALUES and log_line[INTERFACE] == "position2d" and 
                log_line[TYPE:SUBTYPE + 1] == DATA_MESSAGE and int(log_line[INDEX]) > 0):
                # Añade [t, x, y] a la lista de posiciones del obstáculo
                tracks.setdefault(int(log_line[INDEX]), []).append([float(log_line[TIME]), float(log_line[PAYLOAD + X - 1]), float(log_line[PAYLOAD + Y - 1])])

    return {i: np.array(rows) for i, rows in tracks.items()}
