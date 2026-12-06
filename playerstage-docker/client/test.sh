#!/bin/bash
# Uso: test.sh <algoritmo> <csv_pruebas> <sensor> <noise> <estaticos|moviles|todos>
#   estaticos: mapas sin obstáculos móviles
#   moviles:   solo mapas con obstáculos móviles (los que tienen <mapa>.obstacles)
#   todos:     todos los mapas

USO="Uso: test.sh <algoritmo> <csv_pruebas> <sensor> <noise> <estaticos|moviles|todos>"
(($# != 5)) && echo "$USO" && exit 1

if [[ $1 != "vfh" && $1 != "nd" ]]; then
    echo "Algoritmo no soportado. Algoritmos soportados: vfh, nd"
    exit 1
fi
if [[ $3 != "sonar" && $3 != "laser" ]]; then
    echo "sensor no soportado. sensores soportados: sonar, laser"
    exit 1
fi
if [[ $4 != 1 && $4 != 0 ]]; then
    echo "Noise no soportado. Noise soportado: 0, 1"
    exit 1
fi
maps=$5
if [[ $maps != "estaticos" && $maps != "moviles" && $maps != "todos" ]]; then
    echo "Mapas no soportados. Opciones: estaticos, moviles, todos"
    exit 1
fi

PLUGINS=/usr/local/lib/playerstage


iterations=${ITERATIONS:-5}
algorithm=$1
csv_file=$2
sensor=$3
noise=$4
destination="[12, 1, 3]"

VFH_BASE="name \"vfh\" requires [\"position2d:0\" \"$sensor:$noise\"] provides [\"position2d:1\" ]"
ND_BASE="name \"nd\" requires [\"output:::position2d:0\" \"input:::position2d:0\" \"$sensor:2\"] provides [\"position2d:1\"] translate_stuck_time 10.0 translate_stuck_dist 0.10 translate_stuck_angle 10.0 rotate_stuck_time 10.0"

FILTER_DRIVER="driver( name \"max_range_filter\" plugin \"$PLUGINS/libmax_range_filter\" requires [\"$sensor:$noise\"] provides [\"$sensor:2\"] )"
NOISE_DRIVER="driver( name \"${sensor}_noise\" plugin \"$PLUGINS/lib${sensor}_noise\" requires [\"$sensor:0\"] provides [\"$sensor:1\"] )"

[[ $noise == 1 ]] && noise_tag="_noise" || noise_tag=""

IFS=',' read -r -a headers < <(head -n 1 "$csv_file" | tr -d '\r')

ODOM_ERROR="odom_error [0 0.05 0.0 0.05 0.0 0.02]"

apply_noise() {
    local world_file="${1%.cfg}.world"
    if [[ $noise == 1 ]]; then
        sed -i 's/localization "gps"/localization "odom"/' "$world_file"
        sed -i "/localization \"odom\"/a $ODOM_ERROR" "$world_file"
    fi
}

remove_noise() {
    local world_file="${1%.cfg}.world"
    if [[ $noise == 1 ]]; then
        sed -i '/odom_error \[/d' "$world_file"
        sed -i 's/localization "odom"/localization "gps"/' "$world_file"
    fi
}


row=0
while IFS=',' read -r -a values; do
    ((row++))
    vfh="$VFH_BASE"
    nd="$ND_BASE"

    for i in "${!values[@]}"; do
        value="${values[$i]}"
        [[ "$value" == "-1" ]] && continue
        case "$algorithm" in
            vfh) vfh+=" ${headers[$i]} $value" ;;
            nd)  nd+=" ${headers[$i]} $value" ;;
        esac
    done

    case "$algorithm" in
        vfh) config="driver( $vfh )" ;;
        nd)  config="driver( $nd )" ;;
    esac

    for world in /practica/worlds/mapa*.cfg; do
        obstacles_file="${world%.cfg}.obstacles"
        case "$maps" in
            estaticos) [[ -f $obstacles_file ]] && continue ;;
            moviles)   [[ -f $obstacles_file ]] || continue ;;
        esac

        obstacles=()
        [[ -f $obstacles_file ]] && mapfile -t obstacles < <(grep -v '^#' "$obstacles_file" | tr -d '\r' | grep .)
        obstacle_logs=""
        for o in "${obstacles[@]}"; do obstacle_logs+=" \"position2d:${o%% *}\""; done

        filename=$(basename "$world")
        destination=$(grep -F "$filename," /practica/client/csv_configs/map_destinations.csv | grep -Eo "\[.*]")
        [[ $noise == 1 ]] && echo "$NOISE_DRIVER" >> "$world"
        [[ $algorithm == nd ]] && echo "$FILTER_DRIVER" >> "$world"
        echo "$config" >> "$world"
        apply_noise "$world"
        for ((n=1; n<=iterations; n++)); do
        name="$(basename "$world" .cfg)_${algorithm}_${sensor}${noise_tag}_f${row}_${n}_"
        writerlog="driver( name \"writelog\" log_directory \"/practica/logs\" basename \"$name\" requires [\"${sensor}:$noise\" \"position2d:0\"$obstacle_logs] provides [\"log:0\"] alwayson 1 autorecord 1 )"
        echo "$writerlog" >> "$world"
        ( exec player "$world" ) &
        player_pid=$!
        sleep 2

        obstacle_pids=()
        for o in "${obstacles[@]}"; do
            read -r idx speed point <<< "$o"
            dynamic_obstacle "$idx" "$point" "$speed" > /dev/null &
            obstacle_pids+=($!)
        done

        result=$(client "$destination" | grep '^RESULT')
        echo "$(basename "$world") $algorithm $n $result"

        ((${#obstacle_pids[@]})) && kill "${obstacle_pids[@]}" 2>/dev/null && wait "${obstacle_pids[@]}" 2>/dev/null

        kill -INT "$player_pid"
        wait "$player_pid" 2>/dev/null
        sed -i '$d' "$world"
        log=$(ls -t /practica/logs/${name}*.log | head -n 1)
        echo "## $result" >> "$log"
        done
        sed -i '$d' "$world"
        [[ $algorithm == nd ]] && sed -i '$d' "$world"
        [[ $noise == 1 ]] && sed -i '$d' "$world"
        remove_noise "$world"
    done

done < <(tail -n +2 "$csv_file" | tr -d '\r')


