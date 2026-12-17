#!/bin/bash
# Uso: join_conference.sh <codice>     es.: join_conference.sh 2001
# Convenzione: codice 200N  ->  container nr_ueN, account Linphone operatoreN.rc 
 

SERVER_IP="172.22.0.50"
PTT_IP="172.22.0.51"
CONF_NUMBER="3000"
CODE_BASE=2000
 
if [ -z "$1" ]; then # Controllo se il parametro e' vuoto
    echo "Errore: devi specificare il codice operatore."
    echo "Uso: $0 <codice>   (es. $0 2001)"
    exit 1
fi
 
CODICE=$1
 

# 1. DERIVAZIONE DEI PARAMETRI (CONTAINER, ACCOUNT, FREQUENZA) DAL CODICE

if ! [[ "$CODICE" =~ ^[0-9]+$ ]] || [ "$CODICE" -le "$CODE_BASE" ]; then # Controllo che il valore passato sia un numero e sia maggiore di 2000
    echo "Errore: codice non valido '${CODICE}' (atteso ${CODE_BASE}+N, es. 2001)."
    exit 1
fi
 
N=$((CODICE - CODE_BASE))
CONTAINER="nr_ue${N}"
RC_FILE="operatore${N}.rc"
FREQS=(1670 1130 730 510)
# FREQS=(510 730 1130 1670) 
if [ "$N" -gt "${#FREQS[@]}" ]; then # Se N e' maggiore del numero di frequenze ==> Errore
    echo "Errore: nessuna frequenza definita per N=${N}. Estendi FREQS."
    exit 1
fi
FREQ=${FREQS[$((N-1))]} # Assegno la frequenza corretta all'UE in base al suo N
 
if ! docker inspect "${CONTAINER}" >/dev/null 2>&1; then # Controllo che il container esista
    echo "Errore: il container ${CONTAINER} non esiste (codice ${CODICE})."
    exit 1
fi
 
FILE_TONO="/root/tone_${CODICE}.wav"     # File che contiene il tono da riprodurre
FILE_REGISTRATO="/tmp/rx_${CODICE}.wav"  # File che registra l'audio ricevuto
RC_TEMPORANEO="/tmp/op_${CODICE}.rc"     # File temporaneo di configurazione: contiene le credenziali di accesso
 

# 2. VERIFICA E RIPRISTINO ROUTING

echo "[${CONTAINER}] Controllo dello stato della rete per operatore ${CODICE}"
 
if ! docker exec "${CONTAINER}" ip link show uesimtun0 2>/dev/null | grep -q "LOWER_UP"; then
    echo "Errore: l'interfaccia uesimtun0 su ${CONTAINER} non e' attiva. Controlla il Core 5G."
    exit 1
fi
 
# Rotta di default attraverso il tunnel 5G (come farebbe un vero telefono)
if ! docker exec "${CONTAINER}" ip route show default 2>/dev/null | grep -q "dev uesimtun0"; then
    echo "Rotta di default non attraverso uesimtun0. Ora verra' impostata"
    docker exec --privileged "${CONTAINER}" ip route replace default dev uesimtun0
    echo "Rotta di default applicata"
else
    echo "Rotta di default OK (attraverso uesimtun0)"
fi

# Rotte host esplicite verso FreeSWITCH e PTT: ridondanti rispetto alla default via uesimtun0, ma piu' specifiche. 
# Garantiscono che il traffico SIP/RTP e il floor control restino nel tunnel 5G anche se la default viene modificata
if ! docker exec "${CONTAINER}" ip route show dev uesimtun0 2>/dev/null | grep -q "${SERVER_IP}"; then
    echo "Route verso ${SERVER_IP} assente. Iniezione della regola di routing"
    docker exec --privileged "${CONTAINER}" ip route add "${SERVER_IP}" dev uesimtun0 2>/dev/null
    echo "Regola ip route applicata"
else
    echo "Rete OK (regola ip route gia' attiva)."
fi
 
if ! docker exec "${CONTAINER}" ip route show dev uesimtun0 2>/dev/null | grep -q "${PTT_IP}"; then
    echo "Route verso PTT server ${PTT_IP} assente. Iniezione della regola di routing..."
    docker exec --privileged "${CONTAINER}" ip route add "${PTT_IP}" dev uesimtun0 2>/dev/null
    echo "Regola ip route PTT applicata"
else
    echo "Route PTT OK (regola ip route gia' attiva)."
fi

# Attende che il tunnel 5G instradi davvero i pacchetti verso FreeSWITCH
echo "Verifica raggiungibilita' di ${SERVER_IP} attraverso uesimtun0"
RAGGIUNGIBILE=0
for i in 1 2 3 4 5; do
    if docker exec "${CONTAINER}" ping -I uesimtun0 -c 1 -W 2 "${SERVER_IP}" >/dev/null 2>&1; then
        RAGGIUNGIBILE=1
        break
    fi
    echo "  tentativo ${i}/5: nessuna risposta, riprovo..."
    sleep 1
done
if [ "$RAGGIUNGIBILE" -ne 1 ]; then
    echo "Errore: ${SERVER_IP} non raggiungibile da ${CONTAINER} via uesimtun0."
    echo ""
    echo "Il collegamento radio UE-gNB e' probabilmente caduto. Prima di riprovare, digita:"
    echo ""
    echo "    docker restart nr_gnb && sleep 5 && docker restart nr_ue1 nr_ue2 nr_ue3 nr_ue4"
    echo ""
    echo "Poi attendi qualche secondo che uesimtun0 torni attiva e rilancia: $0 ${CODICE}"
    exit 1
fi
echo "Rete verso FreeSWITCH OK"
 

# 3. GENERAZIONE TONO E PULIZIA AUDIO

echo "Generazione del tono a ${FREQ} Hz"
docker exec "${CONTAINER}" sox -n -r 8000 -c 1 -b 16 "${FILE_TONO}" synth 1800 sine "${FREQ}" 2>/dev/null
 
echo "Rimozione di vecchie registrazioni"
docker exec "${CONTAINER}" rm -f "${FILE_REGISTRATO}" 2>/dev/null
 

# 4. GENERAZIONE PROFILO LINPHONE

# Prima di avviare una nuova chiamata lo script si assicura che non ci sia gia' un'istanza di linphonec aperta
if docker exec "${CONTAINER}" pgrep linphonec >/dev/null 2>&1; then
    docker exec "${CONTAINER}" pkill -TERM linphonec 2>/dev/null # Chiusura "gentile"
    for i in 1 2 3 4 5 6; do
        docker exec "${CONTAINER}" pgrep linphonec >/dev/null 2>&1 || break
        sleep 0.5
    done
    docker exec "${CONTAINER}" pkill -9 linphonec 2>/dev/null #Chiusura forzata
    sleep 1 # Lascia a FreeSWITCH il tempo di rimuovere il vecchio membro dalla conferenza
fi
 
docker exec "${CONTAINER}" sh -c "sed \
  -e 's/@USER@/${CODICE}/g' \
  -e 's/@PASSWORD@/PasswordForte${CODICE}/g' \
  -e 's/@SERVER_IP@/${SERVER_IP}/g' \
  /mnt/linphone/operatore.rc.tpl > ${RC_TEMPORANEO}" # Genera il profilo personalizzato
 

# 5. AVVIO AUTOMATICO DEL CLIENT PTT (DEMONE)

echo "[${CONTAINER}] Avvio del servizio PTT per l'operatore ${CODICE} in background"
 
# Killiamo eventuali demoni client PTT rimasti appesi per sicurezza
docker exec "${CONTAINER}" pkill -f ptt_client.py 2>/dev/null
sleep 0.2
 
# Lanciamo il demone:
# - Usiamo il flag -d (detached) e reindirizziamo l'output per non sporcare la CLI interattiva di Linphone
# - Salviamo i log di errore in /tmp/ptt_start_error.log
docker exec -d "${CONTAINER}" sh -c "PYTHONPATH=/opt/ptt/ptt_service:/opt/ptt/ptt_service/ptt_client python3 /opt/ptt/ptt_service/ptt_client/ptt_client.py start-service ${CODICE} ${PTT_IP} > /tmp/ptt_start.log 2> /tmp/ptt_start_error.log"

sleep 2 # Diamo al demone il tempo di completare l'inizializzazione
echo "[OK] Servizio PTT avviato"
 
# In caso di CTRL+C
trap 'echo ""; echo "Interruzione rilevata. Spegnimento demone PTT"; docker exec "${CONTAINER}" pkill -f ptt_client.py 2>/dev/null; exit 1' INT TERM


# 6. CHIAMATA SIP ALLA CONFERENZA

echo "------------------------------------------------------------"
echo " COPIA E INCOLLA I SEGUENTI COMANDI NEL PROMPT DI LINPHONE:"
echo "------------------------------------------------------------"
echo "soundcard use files"                                                  # Linphonec legge/scrive l'audio da file (nessuna scheda audio)
echo "play ${FILE_TONO}"                                                    # File .wav trasmesso alla conferenza (simula il microfono)
echo "record ${FILE_REGISTRATO}"                                            # Audio ricevuto dalla conferenza salvato su disco
echo "call sip:${CONF_NUMBER}@${SERVER_IP}"                                 # INVITE verso FreeSWITCH per entrare nella conferenza
echo "------------------------------------------------------------"
echo " Per uscire dalla chiamata: terminate"                                # BYE, chiude il flusso RTP
echo " Per chiudere Linphone:     quit"                                     # Esce da Linphonec
echo "------------------------------------------------------------"
echo "Avvio di linphonec in corso"
echo ""

LOG_LINPHONE="/tmp/linphone_${CODICE}.log"
echo "Log Linphone: ${CONTAINER}:${LOG_LINPHONE}"
echo ""

docker exec -it "${CONTAINER}" linphonec -c "${RC_TEMPORANEO}" -l "${LOG_LINPHONE}" -d 6
 

# 7. SPEGNIMENTO AUTOMATICO DOPO QUIT

# Arrivare a questo punto significa che linphonec e' stato chiuso regolarmente con 'quit'
echo ""
echo "[${CONTAINER}] Chiusura di Linphone rilevata. Arresto del demone PTT in corso..."
docker exec "${CONTAINER}" pkill -f ptt_client.py 2>/dev/null
 
echo "[OK] Demone PTT spento."