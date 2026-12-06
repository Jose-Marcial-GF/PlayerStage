// dynamic_obstacle.cpp: obstáculo dinámico para Player/Stage.
//
// Mueve un robot entre dos extremos de ida y vuelta, indefinidamente:
//   - Extremo de origen: la posición inicial del robot (la pose que tiene en el .world).
//   - Extremo de destino: las coordenadas de destino pasadas por línea de comandos.
// El robot se controla a través de un position2d del .cfg, cuyo índice se pasa también por
// línea de comandos; así se puede lanzar una instancia por cada obstáculo.
// En cada extremo se para, gira sobre sí mismo hasta mirar al otro extremo y avanza.
//
// Choques: si Stage indica que el robot está atascado durante más de CRASH_TIME segundos
// seguidos (choca con un obstáculo u otro robot), retrocede BACKUP_DISTANCE para tener espacio y
// gira hacia el otro extremo.
//
// Atascos: si Stage indica que el robot sigue atascado durante más de STALL_TIMEOUT segundos 
// seguidos (no consigue retroceder o girar), imprime un error y termina (código de salida 1).
//
// Compilar: g++ dynamic_obstacle.cpp -o dynamic_obstacle $(pkg-config --cflags --libs playerc++)
// Uso:      ./dynamic_obstacle index "[x, y]" speed
//           index: índice del position2d del obstáculo en el .cfg
//           x, y:  coordenadas del destino en el mundo (m)
//           speed: velocidad de avance (m/s)

#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <algorithm>   // std::swap
#include <libplayerc++/playerc++.h>

// Convierte el texto "[x, y]" en dos números. Devuelve false si el formato no es correcto.
static bool str2point(const char* point_str, double* x, double* y) {
    return std::sscanf(point_str, " [ %lf , %lf ]", x, y) == 2;
}

// Lleva un ángulo (rad) al intervalo (-pi, pi], para que el error de rumbo
// sea siempre el giro más corto (p. ej. 350° pasa a ser -10°).
static double normalize_angle(double angle) {
    return std::atan2(std::sin(angle), std::cos(angle));
}

// Limita un valor al intervalo [low, high].
static double clamp(double value, double low, double high) {
    return value < low ? low : (value > high ? high : value);
}

int main(int argc, char *argv[])
{
    using namespace PlayerCc;

    // ---------- Argumentos: son obligatorios, no hay valores por defecto ----------
    if (argc != 4) {
        std::fprintf(stderr, "Uso: %s index \"[x, y]\" speed\n", argv[0]);
        return 1;
    }

    char* end;
    const long index = std::strtol(argv[1], &end, 10);   // 'end' apunta al primer carácter no numérico
    if (*end != '\0' || index < 0) {
        std::fprintf(stderr, "Indice no valido: '%s' (debe ser un entero >= 0)\n", argv[1]);
        return 1;
    }

    double dest_x, dest_y;
    if (!str2point(argv[2], &dest_x, &dest_y)) {
        std::fprintf(stderr, "Destino no valido: '%s' (formato \"[x, y]\")\n", argv[2]);
        return 1;
    }
    
    const double speed = std::strtod(argv[3], &end);   // m/s
    if (*end != '\0' || !(speed > 0)) {
        std::fprintf(stderr, "Velocidad no valida: '%s' (debe ser un numero > 0)\n", argv[3]);
        return 1;
    }

    // ---------- Parámetros del movimiento ----------
    // DISTANCE_EPSILON, ANGLE_EPSILON, MIN_TURNRATE y MAX_TURNRATE tienen los mismos valores
    // que distance_epsilon, angle_epsilon, min_turnrate y max_turnrate_0ms definidos para el algoritmo VFH.
    // DEG2RAD, TURN_GAIN, CRASH_TIME, BACKUP_DISTANCE y STALL_TIMEOUT son constantes propias de este programa.
    const double DEG2RAD          = M_PI / 180.0;    // factor de conversión de grados a radianes
    const double DISTANCE_EPSILON = 0.3;             // m: distancia al extremo a partir de la cual se considera que ha llegado
    const double ANGLE_EPSILON    = 15 * DEG2RAD;    // rad: si el error de rumbo supera este valor, gira sobre sí mismo en lugar de avanzar
    const double MIN_TURNRATE     = 10 * DEG2RAD;    // rad/s: límite inferior de la velocidad angular para evitar giros excesivamente lentos
    const double MAX_TURNRATE     = 30 * DEG2RAD;    // rad/s: límite superior de la velocidad angular
    const double TURN_GAIN        = 2.0;             // ganancia proporcional aplicada al error de rumbo (turnrate = TURN_GAIN * error)
    const double CRASH_TIME       = 1.0;             // s: tiempo mínimo atascado para considerar que ha habido un choque
    const double STALL_TIMEOUT    = 20;              // s: tiempo máximo atascado antes de informar del error
    const double BACKUP_DISTANCE  = 1.0;             // m: distancia de retroceso tras un choque para disponer de espacio para girar

    // ---------- Conexión con Player ----------
    PlayerClient    robot("localhost", 6665);
    Position2dProxy position2d(&robot, index);   // position2d:<index> asociado al obstáculo dinámico

    robot.Read();   // primera lectura, para conocer la posición inicial

    // El robot siempre se dirige a (target_x, target_y); (other_x, other_y) representa el extremo
    // opuesto. Al llegar a un extremo, ambos extremos se intercambian para que el nuevo destino
    // pase a ser el extremo contrario y el robot se desplace continuamente entre ellos.
    double target_x = dest_x,                target_y = dest_y;                // extremo del destino actual
    double other_x  = position2d.GetXPos(),  other_y  = position2d.GetYPos();  // extremo opuesto
    std::printf("Obstaculo position2d:%ld: (%.2f, %.2f) <-> (%.2f, %.2f) a %.2f m/s\n",
                index, other_x, other_y, target_x, target_y, speed);

    double t_not_stalled = position2d.GetDataTime();   // último instante en que el robot no estaba atascado
    bool   backing_up = false;                         // true mientras el robot retrocede tras un choque
    double crash_x = 0, crash_y = 0;                   // posición en la que se produjo el último choque

    // ---------- Bucle principal ----------
    // Se ejecuta indefinidamente hasta que se termina desde fuera (kill) o se produce un error 
    for (;;) {
        robot.Read();   // espera al siguiente paso de simulación sin realizar espera activa
        double x = position2d.GetXPos(), y = position2d.GetYPos();
        double yaw = position2d.GetYaw();
        double t = position2d.GetDataTime();   // tiempo simulado (s)

        // Atasco: demasiado tiempo seguido con Stage indicando que el robot no puede moverse
        if (!position2d.GetStall()) {
            t_not_stalled = t;
        } else if (t - t_not_stalled > STALL_TIMEOUT) {
            position2d.SetSpeed(0, 0);
            std::fprintf(stderr, "ERROR: obstaculo position2d:%ld atascado en (%.2f, %.2f), t = %.1f s\n",
                         index, x, y, t);
            return 1;
        }

        // Choque: lleva más de CRASH_TIME segundos atascado. El nuevo objetivo pasa a ser el
        // extremo opuesto. Antes de girar hacia él, retrocede en línea recta para disponer de
        // espacio suficiente para girar.
        if (!backing_up && t - t_not_stalled > CRASH_TIME) {
            std::swap(target_x, other_x);
            std::swap(target_y, other_y);
            backing_up = true;
            crash_x = x;
            crash_y = y;
        }

        // Retrocediendo: marcha atrás, sin girar, hasta alejarse BACKUP_DISTANCE del punto donde se produjo el choque. 
        // Una vez completado el retroceso, reanuda la navegación hacia el extremo opuesto.
        if (backing_up) {
            // Distancia al punto donde se produjo el choque
            double crash_distance = hypot(crash_x - x, crash_y - y);
            if (crash_distance < BACKUP_DISTANCE) {
                position2d.SetSpeed(-speed, 0);   // retrocede en línea recta
                continue;
            }
            backing_up = false;                   // retroceso completado
        }

        // Distancia al objetivo y error de rumbo: diferencia entre la dirección del objetivo
        // y la orientación actual del robot (error > 0: girar a la izquierda; error < 0: girar a la derecha).
        double distance      = hypot(target_x - x, target_y - y);
        double heading_error = normalize_angle(std::atan2(target_y - y, target_x - x) - yaw);

        // Ha llegado al extremo: el nuevo objetivo pasa a ser el extremo opuesto. Se detiene y
        // espera al siguiente paso de simulación para recalcular la distancia y el rumbo.
        if (distance < DISTANCE_EPSILON) {
            std::swap(target_x, other_x);
            std::swap(target_y, other_y);
            position2d.SetSpeed(0, 0);
            continue;
        }

        if (std::fabs(heading_error) > ANGLE_EPSILON) {
            // No mira al objetivo: gira sobre sí mismo por el sentido más corto, con velocidad
            // proporcional al error (entre el giro mínimo y el máximo)
            double turn_rate = clamp(TURN_GAIN * std::fabs(heading_error), MIN_TURNRATE, MAX_TURNRATE);
            position2d.SetSpeed(0, copysign(turn_rate, heading_error));
        } else {
            // Mira al objetivo: avanza a la velocidad pedida y corrige el rumbo para no desviarse de la recta
            position2d.SetSpeed(speed, clamp(TURN_GAIN * heading_error, -MAX_TURNRATE, MAX_TURNRATE));
        }
    }
    return 0;
}