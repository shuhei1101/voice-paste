#!/usr/bin/env bash
# サーバーの起動の時間と、GPU のメモリの増分のピークを測る。
# 使い方: measure_server.sh {サーバーの Python} {haas_server/src} {モデル} {音声の WAV} {ポート}
# nvidia-smi の GPU 全体の使用量を 0.2 秒ごとに記録し、起動の前との差を出力する。
used() { nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits; }
python=$1 src=$2 model=$3 audio=$4 port=$5
log=$(mktemp)
before=$(used)
begin=$(date +%s.%N)
(cd "$src" && exec "$python" -m haas_server.main "$port" "$model" auto cuda) &
server=$!
(while kill -0 "$server" 2>/dev/null; do used; sleep 0.2; done >"$log") &
until curl -fs "http://127.0.0.1:$port/health" >/dev/null; do
  kill -0 "$server" 2>/dev/null || { echo "起動に失敗した"; exit 1; }
  sleep 0.2
done
ready=$(date +%s.%N)
for _ in 1 2; do
  curl -fs -F "audio=@$audio" -F batch_size=64 "http://127.0.0.1:$port/transcriptions" -o /dev/null -w '%{http_code} %{time_total}s\n'
done
loaded=$(used)
kill "$server"; wait "$server" 2>/dev/null
peak=$(sort -n "$log" | tail -1)
echo "model=$model before_mib=$before peak_mib=$peak delta_peak_mib=$((peak - before)) delta_after_mib=$((loaded - before)) startup_sec=$(echo "$ready - $begin" | bc)"
rm -f "$log"
