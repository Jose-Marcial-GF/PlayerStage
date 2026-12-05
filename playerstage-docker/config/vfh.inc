# Driver VFH+ (Player 2.1.2). __NAV__ lo sustituye run_exp.sh por un índice libre.
# Lista completa de parámetros: documentación del driver "vfh" en playerstage.sourceforge.net
driver
(
  name "vfh"
  requires ["position2d:0" "laser:0"]
  provides ["position2d:__NAV__"]

  # --- límites cinemáticos: iguales a los de ND para una comparativa justa ---
  max_speed 0.3                 # m/s
  max_speed_narrow_opening 0.1
  max_speed_wide_opening 0.3
  max_acceleration 0.2          # m/s^2
  min_turnrate 10               # deg/s
  max_turnrate_0ms 30           # deg/s
  max_turnrate_1ms 30

  # --- seguridad ---
  safety_dist_0ms 0.10          # m
  safety_dist_1ms 0.10
  min_turn_radius_safety_factor 1.0

  # --- histograma ---
  cell_size 0.1
  window_diameter 61
  sector_angle 5
  free_space_cutoff_0ms 2000000.0
  obs_cutoff_0ms 4000000.0
  free_space_cutoff_1ms 2000000.0
  obs_cutoff_1ms 4000000.0
  weight_desired_dir 5.0
  weight_current_dir 1.0

  # --- tolerancia de llegada: igual que goal_tol de ND ---
  distance_epsilon 0.3          # m
  angle_epsilon 15              # deg
)
