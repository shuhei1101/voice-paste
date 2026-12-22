#!/usr/bin/env bash
# PoC のサーバーの起動・停止。使い方: run.sh start {variant} {猶予か -} | run.sh stop
D=/mnt/c/Users/shuhe/AppData/Local/voice-paste-poc-404
PORT="${POC_PORT:-27904}"
case "$1" in
  start)
    rm -f "$D"/{started,stopped}.json "$D/stop" "$D/api_token"
    cp "$(dirname "$0")/server.py" "$D/"
    # Start-Process は新しいプロセスとして起動し、WSL の標準出力を引き継がない
    powershell.exe -NoProfile -Command "Start-Process -FilePath '$(wslpath -w "$D/venv/Scripts/pythonw.exe")' -ArgumentList '$(wslpath -w "$D/server.py")','$2','$PORT','$3'" < /dev/null
    for _ in $(seq 150); do [[ -f $D/started.json ]] && break; sleep 0.2; done
    cat "$D/started.json"; echo ;;
  stop)
    touch "$D/stop"
    for _ in $(seq 100); do [[ -f $D/stopped.json ]] && break; sleep 0.2; done
    cat "$D/stopped.json"; echo ;;
esac
