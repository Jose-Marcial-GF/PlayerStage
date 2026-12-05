#include <cstdio>
#include <cmath>
#include <libplayerc++/playerc++.h>

/**
 * @brief Convierte una cadena "[x, y, yaw]" en un player_pose2d_t.
 * @param[in]  pos_str  Cadena con el formato "[x, y, yaw]": x e y en metros,
 *                      yaw en radianes.
 * @param[out] position Pose donde se escriben los valores leídos.
 */
void str2position(const char* pos_str, player_pose2d_t* position) {
    std::sscanf(pos_str, " [ %lf , %lf , %lf ]", &position->px, &position->py, &position->pa);
}


/**
 * @brief Ejecuta una prueba: envía el objetivo y espera a que termine.
 *
 * @param argc Número de argumentos.
 * @param argv argv[1] es el destino, con el formato "[x, y, yaw]".
 * @return 0 al terminar la prueba.
 */
int main(int argc, char *argv[])
{
    using namespace PlayerCc;

    player_pose2d_t destination;
    str2position(argv[1], &destination);

    const double STILL_TIME = 6;
    const double NO_IMPROVE_TIME = 120;
    const double SAME_POSE = 0.01;

    PlayerClient    robot("localhost", 6665);
    Position2dProxy position2d(&robot, 1);

    robot.Read();
    position2d.GoTo(destination);

    double t_start = position2d.GetDataTime();
    double x_min = position2d.GetXPos(), y_min = position2d.GetYPos();
    double min_distance = hypot(x_min - destination.px, y_min - destination.py);
    double t_min = t_start;

    const char* reason;
    double current_time, current_distance;

    for (;;) {
        robot.Read();
        double x = position2d.GetXPos(), y = position2d.GetYPos();
        current_distance = hypot(x - destination.px, y - destination.py);
        current_time = position2d.GetDataTime();
        if (current_distance < min_distance) { min_distance = current_distance; t_min = current_time; x_min = x; y_min = y; continue;}   // nueva mejor marca

        bool same_pose = hypot(x - x_min, y - y_min) < SAME_POSE;
        if (same_pose && current_time - t_min > STILL_TIME) { reason = "STOP";     break; }
        if (current_time - t_min > NO_IMPROVE_TIME)         { reason = "TIME_OUT"; break; }
    }
    position2d.SetSpeed(0, 0);

    std::printf("RESULT %s %f %f %f %f %f\n",
            reason, t_min, min_distance,
            t_min - t_start, current_time - t_start, current_distance);

    return 0;
}
