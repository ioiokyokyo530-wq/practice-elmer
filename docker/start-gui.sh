#!/bin/bash
# 仮想デスクトップ上で GUI アプリを起動し、ブラウザ (noVNC) から操作できるようにする。
# 使い方: start-gui [コマンド 引数...]  (省略すると ElmerGUI)
set -euo pipefail

[ $# -gt 0 ] || set -- ElmerGUI

export DISPLAY=:1
rm -f /tmp/.X1-lock /tmp/.X11-unix/X1

# VNC はコンテナ内部からのみ接続可能。外部へは websockify 経由で公開する。
Xtigervnc "$DISPLAY" -geometry "${GUI_SIZE:-1440x900}" -depth 24 \
    -SecurityTypes None -localhost yes &
for _ in $(seq 50); do
    [ -S /tmp/.X11-unix/X1 ] && break
    sleep 0.1
done

openbox &
websockify --web /usr/share/novnc 6080 localhost:5901 &

echo "ブラウザで http://localhost:${GUI_PORT:-6080}/vnc.html?autoconnect=1&resize=scale を開いてください"

# アプリを閉じても、次の操作のために開き直す。
while true; do
    "$@" || true
    sleep 1
done
