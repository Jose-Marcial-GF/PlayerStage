# syntax=docker/dockerfile:1
# Player 2.1.2 + Stage 2.1.1 compilados desde fuente sobre Ubuntu 12.04 LTS.
# Requiere en ./src los tarballs:
#   src/player-2.1.2.tar.gz  (https://downloads.sourceforge.net/project/playerstage/Player/2.1.2/player-2.1.2.tar.gz)
#   src/stage-2.1.1.tar.gz   (https://downloads.sourceforge.net/project/playerstage/Stage/2.1.1/stage-2.1.1.tar.gz)
# Build: docker compose build
FROM ubuntu:12.04
ENV DEBIAN_FRONTEND=noninteractive

# Compilador + GTK/gnomecanvas (ventanas de Stage y playerv) + escritorio virtual para VNC.
RUN printf "deb http://old-releases.ubuntu.com/ubuntu precise main restricted universe multiverse\n\
deb http://old-releases.ubuntu.com/ubuntu precise-updates main restricted universe multiverse" > /etc/apt/sources.list \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install -y --force-yes --no-install-recommends \
      build-essential pkg-config libltdl-dev \
      libgtk2.0-dev libgnomecanvas2-dev \
      xvfb x11vnc fluxbox \
 && rm -rf /var/lib/apt/lists/*

# Player/Stage 2.x diseñados para gcc 4.1-4.3; con el gcc 4.6 de 12.04 faltan
# includes implícitos y el linker usa --as-needed.
ENV CFLAGS="-O2 -include string.h -include stdlib.h -include limits.h -include stdio.h" \
    CXXFLAGS="-O2 -fpermissive -include cstring -include cstdlib -include climits -include cstdio" \
    LDFLAGS="-Wl,--no-as-needed" \
    PKG_CONFIG_PATH=/usr/local/lib/pkgconfig

# descomprime automáticamente los .tar.gz locales en /tmp/
ADD src/player-2.1.2.tar.gz /tmp/
ADD src/stage-2.1.1.tar.gz /tmp/

# Player se instala primero porque Stage lo necesita para compilar.
# Stage compila con -std=c99, que oculta definiciones POSIX (_POSIX_PATH_MAX, strdup).
RUN cd /tmp/player-2.1.2 \
 && ./configure \
 && make && make install && ldconfig \
 && cd /tmp/stage-2.1.1 \
 && ./configure CPPFLAGS="-D_POSIX_C_SOURCE=200809L -D_XOPEN_SOURCE=700" \
 && make && make install && ldconfig \
 && rm -rf /tmp/player-2.1.2 /tmp/stage-2.1.1

# Programas del cliente y drivers propios (plugins de Player). Se instalan fuera de
# /practica/client porque esa carpeta se monta como volumen y ocultaría lo compilado:
#   /usr/local/bin/client, /usr/local/bin/dynamic_obstacle
#   /usr/local/lib/playerstage/lib{laser_noise,sonar_noise,max_range_filter}.so
COPY client/client.cpp client/dynamic_obstacle.cpp \
     client/laser_noise.cc client/sonar_noise.cc client/max_range_filter.cc /tmp/client/
RUN cd /tmp/client \
 && g++ -o /usr/local/bin/client client.cpp $(pkg-config --cflags --libs playerc++) \
 && g++ -o /usr/local/bin/dynamic_obstacle dynamic_obstacle.cpp $(pkg-config --cflags --libs playerc++) \
 && mkdir -p /usr/local/lib/playerstage \
 && for d in laser_noise sonar_noise max_range_filter; do \
      g++ -shared -fPIC -o /usr/local/lib/playerstage/lib$d.so $d.cc $(pkg-config --cflags --libs playercore) || exit 1; \
    done \
 && rm -rf /tmp/client

# Arranque del escritorio virtual + VNC, ejecutado cada vez que arranca el contenedor
COPY --chmod=755 <<'EOF' /usr/local/bin/entrypoint.sh
#!/bin/bash
n=$(echo "$DISPLAY" | tr -d :)
rm -f "/tmp/.X$n-lock" "/tmp/.X11-unix/X$n"
Xvfb "$DISPLAY" -screen 0 1600x900x24 -noreset >/tmp/xvfb.log 2>&1 &
sleep 1
fluxbox >/tmp/fluxbox.log 2>&1 &
x11vnc -display "$DISPLAY" -forever -shared -nopw -rfbport 5900 -quiet >/tmp/x11vnc.log 2>&1 &
echo "VNC listo en localhost:5900"
exec "$@"
EOF

WORKDIR /practica
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["sleep", "infinity"]
