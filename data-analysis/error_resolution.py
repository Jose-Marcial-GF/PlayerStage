import sys
import glob
import numpy as np

from log_parser import parse_log, T, X, VX, VYAW

N_DECIMALS = 3
GROUPS = ["logs_vfh_laser", "logs_vfh_sonar", "logs_nd_laser", "logs_nd_sonar"]
SONAR_CONE = 15.0


def find_logs(folder):
    # Listar todos los logs de la carpeta indicada
    return glob.glob(f"{folder}/**/*.log", recursive=True)


def read_logs(paths, sensor):
    # Poses y lecturas del sensor de cada log
    poses, scans, angles = [], [], np.array([])
    for path in paths:
        pose, sensors, laser_angles = parse_log(path)
        if len(pose) >= 2:
            poses.append(pose)
        if len(sensors[sensor]) >= 2:
            scans.append(sensors[sensor][:, 1:])
        if len(laser_angles):
            angles = laser_angles
    return poses, scans, angles


def steps(arrays, column=None):
    # Incrementos de los logs
    diffs = []

    for a in arrays:
        if column is None:
            data = a
        else:
            data = a[:, column]
        increments = np.diff(data, axis=0).ravel()
        diffs.append(increments)
    if not diffs:
        return np.array([])
    return np.round(np.concatenate(diffs), N_DECIMALS)


def distinct_steps(steps):
    # Incrementos distintos y número de veces que aparecen
    values, counts = np.unique(steps, return_counts=True)
    return dict(zip(values.tolist(), counts.tolist()))


def resolution(arrays, column=None):
    # Menor incremento distinto de cero
    values = np.abs(steps(arrays, column))
    values = values[values > 0]
    if len(values) > 0:
        return float(values.min())
    else:
        return np.nan


def time_stats(poses):
    # Estadísticas de los incrementos de tiempo
    dt = steps(poses, T)
    dt = dt[dt > 0]
    return {"min": dt.min(), "p5": np.percentile(dt, 5), "mean": dt.mean(),
            "p95": np.percentile(dt, 95), "max": dt.max(), "std": dt.std()}


def report(folder, group):
    sensor = group.split("_")[-1]
    poses, scans, angles = read_logs(find_logs(folder), sensor)
    print(f"\n===== {group.upper()} =====")
    print("Logs con datos:", len(poses))
    if not poses:
        return

    # Resolución de la odometría
    r = resolution(poses, X)
    print(f"Resolución de posición r: {r} m")
    print(f"Resolución de velocidad lineal: {resolution(poses, VX)} m/s")
    print(f"Resolución de velocidad angular: {resolution(poses, VYAW)} rad/s")

    # Resolución del sensor
    print(f"Resolución de distancia del {sensor}: {resolution(scans)} m")
    if sensor == "laser" and len(angles) > 1:
        print(f"Resolución angular del laser: {np.degrees(angles[1] - angles[0]):.2f}°")
    elif sensor == "sonar":
        print(f"Resolución angular del sonar: cono de {SONAR_CONE}° por sensor (16 sensores)")

    # Resolución del tiempo
    print("Incrementos de tiempo (s -> veces):")
    for step, count in distinct_steps(steps(poses, T)).items():
        print(f"  {step} -> {count}")

    stats = time_stats(poses)
    parts = []
    for name, value in stats.items():
        parts.append(f"{name} = {value:.3f}")
    print("Δt (s): " + ", ".join(parts))

    # Error esperado
    print(f"Error en v = r/Δt (media / peor): {r / stats['mean']:.3f} / {r / stats['min']:.3f} m/s")
    print(f"Error en a = r/Δt² (media / peor): {r / stats['mean']**2:.3f} / {r / stats['min']**2:.3f} m/s²")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        folder = sys.argv[1]
    else:
        folder = "logs"
    for group in GROUPS:
        report(f"{folder}/{group}", group)
