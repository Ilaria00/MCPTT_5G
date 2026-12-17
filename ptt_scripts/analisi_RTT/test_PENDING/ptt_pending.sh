#!/bin/bash

# ptt_pending.sh - Test per dimostrare il limite di PENDING del servizio RTT
#
# Un UE invia due comandi (request, release) quasi insieme, prima che arrivi la risposta al primo.
# Il test mostra che la risposta al request viene abbinata al release (request_id e T0 sbagliati) e che
# la seconda risposta resta senza RTT. Si ripete piu' volte, variando il ritardo tra i due comandi.
#
# Uso:   
# ./ptt_pending.sh
#
# UE gia' in conferenza 

set -u
OUT_FILE="pending_$(date +%Y%m%d_%H%M%S).txt"
exec > >(tee "$OUT_FILE") 2>&1 

UC="nr_ue3"
USER_ID="2003"
GAPS="0 1 2 3"
CLIENT_LOG="/tmp/ptt_start.log"
PYPATH="/opt/ptt/ptt_service:/opt/ptt/ptt_service/ptt_client"
CLIENT_CMD="PYTHONPATH=$PYPATH python3 /opt/ptt/ptt_service/ptt_client/ptt_client.py"

# Interroga client_config.py nel container, misura i byte dei log e converte ns in ms
pyget() { docker exec "$UC" sh -c "PYTHONPATH=$PYPATH python3 -c 'from client_config import $1; print($1)'" </dev/null 2>/dev/null | tr -d '\r\n'; }
size()  { docker exec "$UC" sh -c "wc -c < '$1'" </dev/null 2>/dev/null | tr -d ' \r\n' || echo 0; }
ms()    { local us=$(( ($1 + 500) / 1000 )); printf '%d.%03d ms' $(( us / 1000 )) $(( us % 1000 )); }


valuta() { # Confronta request_id e timestamp (T0, T7) per verificare se la risposta GRANTED e' stata abbinata al comando sbagliato
  local f=$1 r1 r2 t01 t02 t7 rx real rip esito
  r1=$(awk -F'|' '$3=="T0_invio"{print $4}' "$f" | sed -n 1p)
  r2=$(awk -F'|' '$3=="T0_invio"{print $4}' "$f" | sed -n 2p)
  t01=$(awk -F'|' '$3=="T0_invio"{print $1}' "$f" | sed -n 1p)
  t02=$(awk -F'|' '$3=="T0_invio"{print $1}' "$f" | sed -n 2p)
  t7=$(awk -F'|' '$3 ~ /^T7_/{print $1}' "$f" | sed -n 1p)
  rx=$(awk -F'|' '$3=="T7_ricezione"{print $4}' "$f" | sed -n 1p)

  if [ -z "$r1" ] || [ -z "$r2" ] || [ -z "$t7" ]; then
    echo ">>> Tracce incomplete: servono 2 T0_invio e almeno un T7."
    return 1
  fi

  real=$(( t7 - t01 ))
  if   [ "$rx" = "$r2" ]; then rip=$(( t7 - t02 )); esito="comando 2 (SBAGLIATO)"
  elif [ "$rx" = "$r1" ]; then rip=$real;           esito="comando 1 (corretto)"
  else                         rip="";              esito="non chiaro"
  fi

  echo "Comando 1 (request)  request_id: $r1"
  echo "Comando 2 (release)  request_id: $r2   (T0 a $(ms $(( t02 - t01 ))) dal primo)"
  echo "Prima risposta (GRANTED) abbinata a: $esito"
  if [ "$rx" = "$r2" ]; then
    echo "RTT riportato (T7 - T0 del comando 2): $(ms "$rip")"
    echo "RTT reale     (T7 - T0 del comando 1): $(ms "$real")"
    echo ">>> PROBLEMA DIMOSTRATO: la risposta al request e' stata attribuita al release."
  elif [ "$rx" = "$r1" ]; then
    echo ">>> Nessun problema in questa prova: il secondo comando e' partito dopo la risposta al primo."
  fi
}

# Scrive nella pipe FIFO del client i comandi request e release separati dal ritardo scelto 
invia_coppia() {
  local gap=$1 fifo=$2
  if [ "$gap" = 0 ]; then # Ritardo 0 ms
    docker exec "$UC" sh -c "printf 'request STANDARD\nrelease STANDARD\n' > '$fifo'" </dev/null
  else
    docker exec "$UC" sh -c "printf 'request STANDARD\n' > '$fifo'; sleep $(printf '0.%03d' "$gap"); printf 'release STANDARD\n' > '$fifo'" </dev/null
  fi
}


FIFO=$(pyget FIFO_PATH)
CLIENT_TRACE="$(pyget TRACE_DIR)/client_${USER_ID}.log"

echo "[*] Reset: release dagli UE attivi..."
for u in 1 2 3 4; do
  docker exec "nr_ue$u" sh -c "$CLIENT_CMD cmd release STANDARD" </dev/null >/dev/null 2>&1 || true
done
sleep 2

# Esecuzione delle prove
# Per ogni ritardo in GAPS, segna la posizione nei log, invia la coppia di comandi, estrae i nuovi log e valuta l'RTT
n=0
for g in $GAPS; do
  n=$(( n + 1 ))
  off_log=$(size "$CLIENT_LOG")
  off_trace=$(size "$CLIENT_TRACE")

  invia_coppia "$g" "$FIFO"
  sleep 1.5

  tmp=$(mktemp)
  docker exec "$UC" tail -c +$(( off_trace + 1 )) "$CLIENT_TRACE" > "$tmp" 2>/dev/null </dev/null

  echo -e "\n=============== Prova $n (ritardo nominale: $g ms) ==============="
  echo "--- Notifiche stampate dal client"
  docker exec "$UC" tail -c +$(( off_log + 1 )) "$CLIENT_LOG" </dev/null 2>/dev/null | grep -E 'FLOOR_'
  echo "--- Traccia client (ts_ns|componente|checkpoint|request_id|extra)"
  cat "$tmp"
  echo "--- Verdetto"
  valuta "$tmp"
  rm -f "$tmp"
  sleep 1
done