# Driver ND+ (Player 2.1.2). __NAV__ lo sustituye run_exp.sh por un índice libre.
# Lista completa de parámetros: documentación del driver "nd" en playerstage.sourceforge.net
driver
(
  name "nd"
  requires ["output:::position2d:0" "input:::position2d:0" "laser:0"]
  provides ["position2d:__NAV__"]

  # --- límites cinemáticos: iguales a los de VFH ---
  max_speed [0.3 30.0]          # [m/s deg/s]
  min_speed [0.1 10.0]

  # --- tolerancia de llegada: igual que distance/angle_epsilon de VFH ---
  goal_tol [0.3 15.0]           # [m deg]

  # --- seguridad ---
  avoid_dist 0.4                # m, distancia a la que empieza a evitar
  safety_dist 0.10              # m, igual que safety_dist de VFH

  # --- atascos ---
  wait_on_stall 1
  rotate_stuck_time 5.0
  translate_stuck_time 5.0
  translate_stuck_dist 0.15
  translate_stuck_angle 10.0

  laser_buffer 1
)
