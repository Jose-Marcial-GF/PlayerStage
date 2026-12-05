// dynamic_obstacle.cpp: obstáculo dinámico para Player/Stage.
//
// Mueve un robot entre dos extremos de ida y vuelta, indefinidamente:
//   - Extremo de origen: la posición inicial del robot (la pose que tiene en el .world).
//   - Extremo de destino: unas coordenadas que se pasan por línea de comandos.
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
    const long index = std::strtol(argv[1], &end, 10);   // 'end' queda en el primer carácter no numérico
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
    // que distance_epsilon, angle_epsilon, min_turnrate y max_turnrate_0ms del VFH.
    // DEG2RAD, TURN_GAIN, CRASH_TIME, BACKUP_DISTANCE y STALL_TIMEOUT son propias de este programa.
    const double DEG2RAD          = M_PI / 180.0;
    const double DISTANCE_EPSILON = 0.3;             // m: a esta distancia del extremo se considera que ha llegado
    const double ANGLE_EPSILON    = 15 * DEG2RAD;    // rad: si el error de rumbo es mayor, gira en el sitio en vez de avanzar
    const double MIN_TURNRATE     = 10 * DEG2RAD;    // rad/s: giro mínimo (evita quedarse casi parado al acercarse al rumbo)
    const double MAX_TURNRATE     = 30 * DEG2RAD;    // rad/s: giro máximo
    const double TURN_GAIN        = 2.0;             // el giro es proporcional al error de rumbo: turnrate = TURN_GAIN * error
    const double CRASH_TIME       = 1.0;             // s: tiempo seguido atascado a partir del cual se considera un choque
    const double STALL_TIMEOUT    = 20;              // s: tiempo seguido atascado a partir del cual se da el aviso
    const double BACKUP_DISTANCE  = 1.0;             // m: distancia que retrocede tras un choque, para tener espacio para girar

    // ---------- Conexión con Player ----------
    PlayerClient    robot("localhost", 6665);
    Position2dProxy position2d(&robot, index);   // position2d:<index> = el robot que se mueve

    robot.Read();   // primera lectura, para conocer la posición inicial

    // El robot siempre se dirige a (target_x, target_y); (other_x, other_y) es el extremo
    // opuesto. Al llegar a un extremo se intercambian, y así el robot va y vuelve.
    double target_x = dest_x,                target_y = dest_y;                // primero va al destino
    double other_x  = position2d.GetXPos(),  other_y  = position2d.GetYPos();  // y vuelve al origen
    std::printf("Obstaculo position2d:%ld: (%.2f, %.2f) <-> (%.2f, %.2f) a %.2f m/s\n",
                index, other_x, other_y, target_x, target_y, speed);

    double t_not_stalled = position2d.GetDataTime();   // último instante en que NO estaba atascado
    bool   backing_up = false;                         // true mientras retrocede tras un choque
    double crash_x = 0, crash_y = 0;                   // posición donde se produjo el último choque

    // ---------- Bucle principal: indefinido, el programa se termina desde fuera (kill) ----------
    for (;;) {
        robot.Read();   // bloquea hasta el siguiente paso de simulación, así que no hay espera activa
        double x = position2d.GetXPos(), y = position2d.GetYPos();
        double yaw = position2d.GetYaw();
        double t = position2d.GetDataTime();   // tiempo simulado (s)

        // Aviso de atasco: demasiado tiempo seguido con Stage indicando que no puede moverse
        if (!position2d.GetStall()) {
            t_not_stalled = t;
        } else if (t - t_not_stalled > STALL_TIMEOUT) {
            position2d.SetSpeed(0, 0);
            std::fprintf(stderr, "ERROR: obstaculo position2d:%ld atascado en (%.2f, %.2f), t = %.1f s\n",
                         index, x, y, t);
            return 1;
        }

        // Choque: lleva más de CRASH_TIME segundos atascado. El nuevo objetivo es el extremo 
        // opuesto, y antes de girar hacia él retrocede en línea recta, debido a que puede
        // no tener espacio para girar. 
        if (!backing_up && t - t_not_stalled > CRASH_TIME) {
            std::swap(target_x, other_x);
            std::swap(target_y, other_y);
            backing_up = true;
            crash_x = x;
            crash_y = y;
        }

        // Retrocediendo: marcha atrás, sin girar, hasta alejarse BACKUP_DISTANCE del punto donde se produjo el choque. 
        // Después continúa con el bucle normal, que ya tiene como objetivo el extremo opuesto.
        if (backing_up) {
            // Distancia al punto donde se produjo el choque
            double crash_distance = hypot(crash_x - x, crash_y - y);
            if (crash_distance < BACKUP_DISTANCE) {
                position2d.SetSpeed(-speed, 0);   // retrocede en línea recta
                continue;
            }
            backing_up = false;
        }

        // Distancia al objetivo y error de rumbo: diferencia entre el ángulo hacia el
        // objetivo y el ángulo al que mira el robot (positivo = hay que girar a la izquierda).
        double distance      = hypot(target_x - x, target_y - y);
        double heading_error = normalize_angle(std::atan2(target_y - y, target_x - x) - yaw);

        // Ha llegado al extremo: el nuevo objetivo es el extremo opuesto. Se para y se espera
        // al siguiente paso, para recalcular distancia y rumbo con el nuevo objetivo.
        if (distance < DISTANCE_EPSILON) {
            std::swap(target_x, other_x);
            std::swap(target_y, other_y);
            position2d.SetSpeed(0, 0);
            continue;
        }

        if (std::fabs(heading_error) > ANGLE_EPSILON) {
            // No mira al objetivo: gira en el sitio hacia el lado más corto, con velocidad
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