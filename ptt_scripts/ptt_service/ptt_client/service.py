""" 
    service.py - Rappresenta il demone in ascolto.
    Descrizione: tiene aperta la connessione di rete e ascolta i comandi da perte dell'utente
    e le risposte da parte del server.
"""

import os
import socket
import struct
import subprocess
import threading
import time
import signal, sys

from common.constants import (
    ACTION_SUBTYPE, PRIOS, make_rid, CAUSES_DENIED, REASONS_REVOKED, NAMES_ACK, SOURCES_ACK, DURATION_INFINITE
)
from common import packets
from common.ptt_trace import TraceBuffer
from client_config import FIFO_PATH, TRACE_DIR, EXPECTED_RESULTS

PENDING = {} # Memorizzo l'ultima richiesta che e' in attesa di una risposta
PENDING_lock = threading.Lock()


def get_interface_ip(iface):
    """ 
        Il traffico deve passare dentro il tunnel di rete virtuale.
        Questa funzione interroga il SO per scoprire l'indirizzo IPv4 assegnato a quella specifica scheda in quel momento.
        Questo indirizzo serve per configurare la sorgente della connessione UDP.

        Usa 'subprocess.check_output()' per dialogare direttamente con il SO che restituisce dei bytes.
        Infatti usiamo 'decode' per attenere una stringa.
        Il valore di o e' ad esempio " 3: uesimtun0    inet 192.168.100.3/32 scope global uesimtun0 "
    """
    command = ["ip", "-4", "-o", "addr", "show", "dev", str(iface)]
    try:
        o = subprocess.check_output(command, stderr=subprocess.DEVNULL).decode()
        tokens = o.split()
        if "inet" in tokens:
            inet_index = tokens.index("inet")
            indirizzo_ip = tokens[inet_index + 1].split("/")[0]
            return indirizzo_ip
    except (subprocess.CalledProcessError, FileNotFoundError): # Comando eseguito ma fallito o comando non trovato
        pass
    return ""


def format_output(result, fields, rtt_str):
    """
        Traforma i dati decodificati in un testo chiaro da stampare sul terminale.
    """
    if result == "GRANTED":
        durata = "infinita" if fields["durata"] == DURATION_INFINITE else f"{fields['durata']}s"
        return (f"FLOOR_GRANTED | Duration: {durata} | Audio SSRC: {fields['audio_ssrc']} " f"| Prio: {fields['prio']}{rtt_str}")
    if result == "DENIED":
        cause = CAUSES_DENIED.get(fields["causa"], "Generica")
        return f"FLOOR_DENIED | Causa: {cause} | Prio Corrente: {fields['prio_corrente']}{rtt_str}"
    if result == "REVOKED":
        return f"FLOOR_REVOKED | Turno revocato! Motivo: {REASONS_REVOKED.get(fields['causa'], fields['causa'])}"
    if result == "ACK":
        return (f"FLOOR_ACK | Confermato: {NAMES_ACK.get(fields['msg'], fields['msg'])} "
                f"| Source: {SOURCES_ACK.get(fields['source'], fields['source'])}{rtt_str}")
    return f"Subtype sconosciuto: {fields}"



def listen_udp_network(sock, trace):
    """ 
        Implementa il Thread di ascolto della rete UDP; attende le risposte del server PTT.

        Il timeout e' importante: il thread si sveglia ogni secondo in modo tale da potersi chiudere
        se il programma principale si e' spento ad esempio a seguito di un CTRL+C.

        Quando arriva un pacchetto questo viene decodificato. Poi controlla se si tratta di una risposta diretta a un comando del client,
        in tal caso recupera rid e t0 e calcola l'RTT.
    """
    while True: 
        try:
            data, _ = sock.recvfrom(1024) # Il programma si blocca temporaneamente su questa riga in attesa che arrivino dati dalla rete
            t_r = time.time_ns() # Tempo di ricezione: memorizza l'istante in cui arriva un messaggio
        except socket.timeout: 
            continue
        except OSError:
            break 

        try:
            decoded_pkt = packets.decode_server_packet(data)
        except struct.error: continue # Se il pacchetto e' troncato viene scartato
        if decoded_pkt is None: continue #Non e' un RTCP valido

        result, fields = decoded_pkt

        rid, rtt_str = None, ""
        if result in EXPECTED_RESULTS:
            with PENDING_lock:
                pend = PENDING.pop("req", None)
            if pend:
                rid = pend["rid"]
                rtt_str = f" | RTT: {(t_r - pend['t0']) / 1_000_000:.3f} ms"

        extra = ";".join(f"{k}={v}" for k, v in fields.items())
        trace.add("T7_ricezione" if rid else "T7_notifica", rid or "-", f"esito={result};{extra}", t_r)
        print(f"\n{format_output(result, fields, rtt_str)}", flush=True)


def run_daemon_service(user_number, server_host, server_port, source_ip, iface):
    """
        Forza il traffico sul tunnel 5G con il comando "ip route replace <IP_DEL_SERVER> dev <NOME_INTERFACCIA>"
        (altrimenti il traffico non passerebbe attravero il core).

        Crea un oggetto di tipo TraceBuffer per la scrittura dei log su disco.

        Inizializza la socket UDP (indirizzo sorgente = IP dell'UE cioe' il mittente) e crea un thread parallelo che monitora le risposte del server PTT.

        Crea la pipe FIFO per ricevere i messaggi dall'utente, con permessi 0o660 (solo proprietario file e suo gruppo possono scriverci dentro).
        Apre la FIFO in modalita' 0_RDWR:
         -  Aprire la pipe in sola lettura, significherebbe ricevere un EOF quando il client finisce di scrivere il comando, interrompendo il ciclo "for l in fifo" 
            e costringendo il demone a riaprire continuamente il file, consumando molta CPU.
            Aprire la pipe sia in lettura che in scrittura significa avere il canale sempre aperto perche' c'e' almeno un processo connesso in scrittura (il demone stesso).
         -  Riaprire la pipe ogni volta creerebbe una finestra temporale in cui nessun lettore e' attivo,
            facendo fallire l'apertura non bloccante
        
        Legge i messaggi inviati dall'utente e costruisce il pacchetto da inviare al server.

        Aggiorna PENDING, invia il pacchetto al server e aggiunge una traccia.
    """
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0)) # Necessario per chiudere in modo pulito il programma
    ssrc = int(user_number)

    r = subprocess.run(["ip", "route", "replace", server_host, "dev", iface], capture_output=True, text=True)
    if r.returncode != 0:
        print(f"[DEMONE PTT] Attenzione: route verso {server_host} non impostata: {r.stderr.strip()}", flush=True)

    trace = TraceBuffer(TRACE_DIR / f"client_{user_number}.log", "client")
    
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((source_ip, 0))
    sock.settimeout(1.0)

    # daemon=True: se il programma principale si spegne, si spegne automaticamente anche il thread
    threading.Thread(target=listen_udp_network, args=(sock, trace), daemon=True).start() 
    print(f"[DEMONE PTT] Servizio avviato per l'utente {user_number} su IP {source_ip}.", flush=True)

    if os.path.exists(FIFO_PATH): os.remove(FIFO_PATH)
    os.mkfifo(FIFO_PATH, 0o660) 
    try:
        fd = os.open(FIFO_PATH, os.O_RDWR)
        with os.fdopen(fd, "r") as fifo:
            for l in fifo:
                cmd = l.strip().split()
                if not cmd: continue

                action = cmd[0].lower()
                prio = cmd[1].upper() if len(cmd) > 1 else "STANDARD"
                if action not in ACTION_SUBTYPE or prio not in PRIOS:
                    continue

                t0 = time.time_ns() # Cattura l'istante di tempo immeditamente precedente all'invio (T0)
                if action == "request":
                    pkt = packets.build_request(ssrc, PRIOS[prio], t0)
                else: 
                    pkt = packets.build_release(ssrc, t0, ack_required=True)
                rid = make_rid(ssrc, t0)

                with PENDING_lock:
                    PENDING["req"] = {"rid": rid, "t0": t0}
                
                sock.sendto(pkt, (server_host, server_port))
                trace.add("T0_invio", rid, f"azione={action};prio={prio}", t0)
    except KeyboardInterrupt:
        pass # Intercetta il comando CTRL+C da terminale per spegnere il servizio senza crashare
    finally:
        if os.path.exists(FIFO_PATH): os.remove(FIFO_PATH)
        sock.close()
        trace.close()