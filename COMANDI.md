# Variabili ambiente
export PTT="PYTHONPATH=/opt/ptt/ptt_service:/opt/ptt/ptt_service/ptt_client python3 /opt/ptt/ptt_service/ptt_client/ptt_client.py"

# Avviare i container
# Modalità 1: immagini precompilate (pull facoltativo)
docker compose -f environment/docker-compose.yaml pull
docker compose -f environment/docker-compose.yaml up -d
# Modalità 2: build locale
docker compose -f environment/docker-compose.yaml up -d --build
# oppure senza cache:
docker compose -f environment/docker-compose.yaml build --no-cache webui nr_gnb nr_ue1 freeswitch ptt_server
docker compose -f environment/docker-compose.yaml up -d


# Entrata in conferenza dei 4 UE
./join_conference.sh 2001
./join_conference.sh 2002
./join_conference.sh 2003
./join_conference.sh 2004


# Comandi per FreeSWITCH
docker exec freeswitch fs_cli -x "conference riunione list"
docker exec freeswitch fs_cli -x "conference riunione json_list"   # è l'output che legge il server PTT



# Test del Floor Control
docker exec nr_ue3 sh -c "$PTT cmd request"                  # STANDARD
docker exec nr_ue3 sh -c "$PTT cmd request IMMINENT_PERIL"
docker exec nr_ue3 sh -c "$PTT cmd request EMERGENCY"
docker exec nr_ue3 sh -c "$PTT cmd release"


# Log lato server PTT
docker logs ptt_server


# Log lato client PTT
docker exec nr_ue3 tail -f /tmp/ptt_start.log


# Log: eventi del Floor Control
tail -f environment/ptt_server/ptt_logs/floor_events.log


# Tracce lato server PTT
cat ptt_scripts/ptt_service/ptt_server/traces/server.log


# Tracce lato client PTT
cat ptt_scripts/ptt_service/ptt_client/traces/client_200N  # Con N in [1, 2, 3 4]