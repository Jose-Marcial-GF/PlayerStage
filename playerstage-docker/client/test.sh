#!/bin/bash
# Uso: loop.sh <algoritmo> <csv_pruebas> <sensor> <noise>

(($# != 4)) && echo "Uso: loop.sh <algoritmo> <csv_pruebas> <sensor> <noise>" && exit 1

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

iterations=5
algorithm=$1
csv_file=$2
sensor=$3
noise=$4
destination="[12, 1, 3]"

# Configuración base de los algoritmos
# $sensor:$noise → laser:0 / sonar:0 sin ruido, laser:1 / sonar:1 con ruido (lo da el driver <sensor>_noise)
VFH_BASE="name \"vfh\" requires [\"position2d:0\" \"$sensor:$noise\"] provides [\"position2d:1\" ]"
ND_BASE="name \"nd\" requires [\"output:::position2d:0\" \"input:::position2d:0\" \"$sensor:$noise\"] provides [\"position2d:1\"] translate_stuck_time 10.0 translate_stuck_dist 0.10 translate_stuck_angle 10.0 rotate_stuck_time 10.0"

# Driver de ruido del sensor (client/<sensor>_noise.cc): lee <sensor>:0 y ofrece <sensor>:1
NOISE_DRIVER="driver( name \"${sensor}_noise\" plugin \"/practica/client/lib${sensor}_noise\" requires [\"$sensor:0\"] provides [\"$sensor:1\"] )"
if [[ $noise == 1 && ! -f /practica/client/lib${sensor}_noise.so ]]; then
    g++ -shared -fPIC -o /practica/client/lib${sensor}_noise.so /practica/client/${sensor}_noise.cc \
        $(pkg-config --cflags --libs playercore) || exit 1
fi

# Parte del nombre del log que indica si hay ruido
[[ $noise == 1 ]] && noise_tag="_noise" || noise_tag=""

# Guardar en la variable headers los nombres de los parámetros a probar (cabecera del CSV)
IFS=',' read -r -a headers < <(head -n 1 "$csv_file" | tr -d '\r')

# Error de odometría de Stage: [x xstd y ystd theta thetastd] (media y desviación típica)
ODOM_ERROR="odom_error [0 0.05 0.0 0.05 0.0 0.02]"

# Activa la odometría con ruido en el .world del mapa ($1 = ruta del .cfg)
apply_noise() {
    local world_file="${1%.cfg}.world"
    if [[ $noise == 1 ]]; then
        sed -i 's/localization "gps"/localization "odom"/' "$world_file"
        sed -i "/localization \"odom\"/a $ODOM_ERROR" "$world_file"
    fi
}

# Deshace apply_noise: quita odom_error y vuelve a "gps" ($1 = ruta del .cfg)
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

    # Sobreescribir los parámetros a probar
    for i in "${!values[@]}"; do
        value="${values[$i]}"
        [[ "$value" == "-1" ]] && continue
        case "$algorithm" in
            vfh) vfh+=" ${headers[$i]} $value" ;;
            nd)  nd+=" ${headers[$i]} $value" ;;
        esac
    done

    # Asignar a config la entrada del driver elegido y configurado
    case "$algorithm" in
        vfh) config="driver( $vfh )" ;;
        nd)  config="driver( $nd )" ;;
    esac

    for world in /practica/worlds/mapa*.cfg; do
        echo $world

        filename=$(echo $world | grep -Eo "map.*.cfg")
        destination=$(cat /practica/client/destination.csv | grep -E $filename | grep -Eo "\[.*]")
        [[ $noise == 1 ]] && echo "$NOISE_DRIVER" >> "$world"
        echo "$config" >> "$world"
        apply_noise "$world"
        for ((n=1; n<=iterations; n++)); do
        name="$(basename "$world" .cfg)_${algorithm}_${sensor}${noise_tag}_f${row}_${n}_"
        writerlog="driver( name \"writelog\" log_directory \"/practica/logs\" basename \"$name\" requires [\"${sensor}:$noise\" \"position2d:0\"] provides [\"log:0\"] alwayson 1 autorecord 1 )"
        echo "$writerlog" >> "$world"
        ( exec player "$world" ) &
        player_pid=$!
        sleep 2
        
        result=$(./client "$destination" | grep '^RESULT')
        echo "$(basename "$world") $algorithm $n $result"


        kill -INT "$player_pid"
        wait "$player_pid" 2>/dev/null
        sed -i '$d' "$world"
        log=$(ls -t /practica/logs/${name}*.log | head -n 1)
        echo "## $result" >> "$log"
        done
        sed -i '$d' "$world"                              # quita el algoritmo
        [[ $noise == 1 ]] && sed -i '$d' "$world"         # quita el driver de ruido
        remove_noise "$world"
    done

done < <(tail -n +2 "$csv_file" | tr -d '\r')


