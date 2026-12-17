#!/bin/bash

# ptt_nat_test.sh - Dimostra un limite del testbed: Floor Revoked non recapitato dopo inattivita'.
#
# Scenario:
#   1. UE3 richiede il turno (STANDARD) e lo ottiene
#   2. UE3 non invia piu' nulla per NAT_WAIT secondi (> 120 s, timeout conntrack dell'UPF)
#   3. UE2 richiede il turno (STANDARD): 20 > 10, scalza UE3 -> il server invia Floor Revoked a UE3
#   4. UE2 rilascia il turno
#
# Uso:
#   sudo ./ptt_nat_test.sh                  prova principale: attesa 150 s, il Revoked si perde
#   sudo NAT_WAIT=10 ./ptt_nat_test.sh      prova di controllo: attesa breve, il Revoked arriva
#
# UE2 e UE3 devono gia' essere in conferenza

set -u 

PTT_CONTAINER="ptt_server"    
FS_CONTAINER="freeswitch"   
UPF_CONTAINER="upf"          
UE_PREFIX="nr_ue"             
CONF="riunione"         
STEP_DELAY=3         
OUT_BASE="./ptt_nat_test"
CLIENT_LOG="/tmp/ptt_start.log" 
NAT_WAIT="${NAT_WAIT:-150}"   
CLIENT_CMD="PYTHONPATH=/opt/ptt/ptt_service:/opt/ptt/ptt_service/ptt_client python3 /opt/ptt/ptt_service/ptt_client/ptt_client.py"

OUT_BASE=$(realpath -m "$OUT_BASE")
OUT="$OUT_BASE/$(date +%Y%m%d_%H%M%S)_wait${NAT_WAIT}s"
mkdir -p "$OUT"

# Funzioni utili
ts()     { date +%s.%N; }
info()   { echo "[*] $*"; }
warn()   { echo "[!] $*" >&2; }
exists() { docker inspect "$1" >/dev/null 2>&1; }
step()   { echo "$(ts) $*" | tee -a "$OUT/steps.log"; }

# Salva in freeswitch_state.txt chi e' in conferenza e chi ha il microfono aperto
fs_snapshot() {
  exists "$FS_CONTAINER" || return 0
  { echo "# $1  [$(ts)]"
    docker exec "$FS_CONTAINER" fs_cli -x "conference $CONF list" </dev/null 2>&1
    echo
  } >> "$OUT/freeswitch_state.txt"
}

# Salva in upf_conntrack.txt le voci NAT verso la porta 9999
nat_snapshot() {  
  { echo "# $1 [$(ts)]"
    echo "conntrack UDP verso la porta 9999"
    docker exec "$UPF_CONTAINER" sh -c \
      'conntrack -L -p udp 2>/dev/null | grep 9999 || grep 9999 /proc/net/nf_conntrack 2>/dev/null' </dev/null 2>&1
    echo
  } >> "$OUT/upf_conntrack.txt"
}

# UE esegue un comando
client() {   
  step "UE$1 $2 STANDARD"
  docker exec "${UE_PREFIX}$1" sh -c "$CLIENT_CMD cmd $2 STANDARD" </dev/null
  sleep "$STEP_DELAY"
  fs_snapshot "dopo UE$1 $2"
}


# Funzione principale

# Aspetta che scadano eventuali sessioni NAT [UNREPLIED] residue (30s) prima di iniziare
for i in $(seq 1 40); do
  docker exec "$UPF_CONTAINER" sh -c 'grep 9999 /proc/net/nf_conntrack | grep -q UNREPLIED' </dev/null 2>/dev/null || break
  sleep 1
done


info "Reset iniziale"
for ue in 1 2 3 4; do
  exists "${UE_PREFIX}${ue}" && docker exec "${UE_PREFIX}${ue}" sh -c "$CLIENT_CMD cmd release STANDARD" </dev/null >/dev/null 2>&1
  sleep 0.5
done
sleep 2
fs_snapshot "stato iniziale"

# Punto di partenza dei log
SINCE=$(date -u +%Y-%m-%dT%H:%M:%S.%NZ)
OFF2=$(docker exec "${UE_PREFIX}2" sh -c "wc -c < $CLIENT_LOG" 2>/dev/null | tr -d ' \r\n' || echo 0)
OFF3=$(docker exec "${UE_PREFIX}3" sh -c "wc -c < $CLIENT_LOG" 2>/dev/null | tr -d ' \r\n' || echo 0)

# Scenario
step " INIZIO (NAT_WAIT=${NAT_WAIT}s) "
client 3 request                               
step "ATTESA ${NAT_WAIT}s: UE3 in silenzio"    
sleep "$NAT_WAIT"
nat_snapshot "dopo attesa ${NAT_WAIT}s"
client 2 request  # UE2 scalza UE3 -> Floor Revoked a UE3
client 2 release                            
sleep 1
nat_snapshot "fine"
step " FINE "

# Raccoglie i log
docker logs "$PTT_CONTAINER" --since "$SINCE" > "$OUT/ptt_server.log" 2>&1
docker exec "${UE_PREFIX}2" tail -c +$((OFF2 + 1)) "$CLIENT_LOG" > "$OUT/ue2.log" 2>/dev/null </dev/null
docker exec "${UE_PREFIX}3" tail -c +$((OFF3 + 1)) "$CLIENT_LOG" > "$OUT/ue3.log" 2>/dev/null </dev/null

{
  echo "Attesa di UE3                       : ${NAT_WAIT} s"
  echo "Prelazioni nel log del server       : $(grep -c 'PREEMPTION' "$OUT/ptt_server.log")"
  echo "Voci conntrack [UNREPLIED] sull'UPF : $(grep -c 'UNREPLIED' "$OUT/upf_conntrack.txt")"
  echo "FLOOR_REVOKED nel log di UE3        : $(grep -c 'FLOOR_REVOKED' "$OUT/ue3.log")"
  echo -e "\n--- log del server ---\n$(cat "$OUT/ptt_server.log")"
  echo -e "\n--- log di UE3 ---\n$(cat "$OUT/ue3.log")"
} | tee "$OUT/verdetto.txt"