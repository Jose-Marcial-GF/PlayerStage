# syntax=docker/dockerfile:1
# Player 2.1.2 + Stage 2.1.1 compilados desde fuente sobre Ubuntu 12.04 LTS.
# Requiere en ./src los tarballs:
#   src/player-2.1.2.tar.gz  (https://downloads.sourceforge.net/project/playerstage/Player/2.1.2/player-2.1.2.tar.gz)
#   src/stage-2.1.1.tar.gz   (https://downloads.sourceforge.net/project/playerstage/Stage/2.1.1/stage-2.1.1.tar.gz)
# Build: docker compose build
FROM ubuntu:12.04
ENV DEBIAN_FRONTEND=noninteractive

# 12.04 ya no tiene soporte: sus paquetes están en old-releases.
# Compilador + GTK/gnomecanvas (ventanas de Stage y playerv) + escritorio virtual para VNC.
RUN printf "deb http://old-releases.ubuntu.com/ubuntu precise main restricted universe multiverse\n\
deb http://old-releases.ubuntu.com/ubuntu precise-updates main restricted universe multiverse" > /etc/apt/sources.list \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install -y --force-yes --no-install-recommends \
      build-essential pkg-config libltdl-dev \
      libgtk2.0-dev libgnomecanvas2-dev \
      xvfb x11vnc fluxbox \
 && rm -rf /var/lib/apt/lists/*

# Player/Stage 2.x se escribieron para gcc 4.1-4.3; con el gcc 4.6 de 12.04 faltan
# #includes implícitos y el enlazador usa --as-needed. Estas opciones lo compensan.
ENV CFLAGS="-O2 -include string.h -include stdlib.h -include limits.h -include stdio.h" \
    CXXFLAGS="-O2 -fpermissive -include cstring -include cstdlib -include climits -include cstdio" \
    LDFLAGS="-Wl,--no-as-needed" \
    PKG_CONFIG_PATH=/usr/local/lib/pkgconfig

# ADD descomprime automáticamente los .tar.gz locales en /tmp/<nombre>-<versión>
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

# Arranque del escritorio virtual + VNC: se ejecuta cada vez que arranca el contenedor.
COPY --chmod=755 <<'EOF' /usr/local/bin/entrypoint.sh
#!/bin/bash
# Si el contenedor se reinicia, quedan el bloqueo y el socket de la sesión anterior y Xvfb no arranca.
rm -f "/tmp/.X${DISPLAY#:}-lock" "/tmp/.X11-unix/X${DISPLAY#:}"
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
