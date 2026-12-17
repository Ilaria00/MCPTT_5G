#!/usr/bin/env python3
"""
    ptt_client.py - Interfaccia principale (CLI) del Client PTT.
    Descrizione: gestisce l'input dal terminale, valid ai comandi e decide se avviare 
    il servizio in background (mode=start-service) oppure inviare un comando di Floor Control (mode=cmd)

    Modalità di avvio:
        start-service: python3 ptt_client.py start-service [user_number] [server_host] [server_port] [iface]
        Descrizione: demone in ascolto dei comandi da parte dell'utente e delle rispsote da parte del server; da lanciare una sola volta.

        mode cmd: python3 ptt_client.py cmd request/release [prio]
        Descrizione: invia i comandi request/release al demone in ascolto e poi termina; per funzionare il demone deve essere gia' attivo.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent)) # Necessario per importare i file dentro "common"

import os
import socket
import errno
from common.constants import ACTION_SUBTYPE, PRIOS
from client_config import FIFO_PATH, DEFAULT_USERS, DEFAULT_SERVER_HOST, DEFAULT_SERVER_PORT, DEFAULT_IFACE
from service import get_interface_ip, run_daemon_service

def main():
    if len(sys.argv) < 2: # CONTROLLO DEGLI ARGOMENTI
        print("Uso: ptt_client.py <start-service|cmd> [argomenti...]", file=sys.stderr)
        sys.exit(1)

    mode = sys.argv[1]

    if mode == "start-service": # AVVIO DEL SERVIZIO IN BACKGROUND
        """ 
            Se non specifichiamo l'utente (es. 2001), legge il nome del container e cerca nel
            dizionario DEFAULT_USERS il valore corrispondente per conoscere l'id dell'utente (es. 2001).
            Se l'utente non viene specificato e non esiste un valore di default oppure se non e' un intero valido a 32 bit, 
            il programma genera un errore.
        """
        container_id = socket.gethostname()
        default_user = DEFAULT_USERS.get(container_id)

        # Controllo parametro user_number
        user_number = sys.argv[2] if len(sys.argv) > 2 else default_user
        if not user_number:
            print(f"Errore: Utente non specificato e nessun default per il container '{container_id}'.", file=sys.stderr)
            sys.exit(2)

        if not (user_number.isascii() and user_number.isdigit() and len(user_number) == 4):
            print(f"Erroe: utente '{user_number}' non valido (servono 4 cifre, es. 2001).", file=sys.stderr)
            sys.exit(2)

        # Parametri di rete (Host, Porta, Interfaccia) e dell'IP dell'UE
        server_host = sys.argv[3] if len(sys.argv) > 3 else DEFAULT_SERVER_HOST
        try:
            server_port = int(sys.argv[4]) if len(sys.argv) > 4 else DEFAULT_SERVER_PORT
        except ValueError:
            print("Errore: Porta server non valida, deve essere un numero intero valido", file=sys.stderr)
            sys.exit(2)

        iface = sys.argv[5] if len(sys.argv) > 5 else DEFAULT_IFACE
        source_ip = get_interface_ip(iface)
        if not source_ip:
            print(f"Errore tunnel 5G: nessun IPv4 su {iface}", file=sys.stderr)
            sys.exit(3)

    
        run_daemon_service(user_number, server_host, server_port, source_ip, iface)

    elif mode == "cmd":  # RICEZIONE DEI COMANDI (request o release) E INTERAZIONE CON IL SERVIZIO (start-service)
        if len(sys.argv) < 3:
            print("Specificare l'azione: ptt_client.py cmd [request|release]", file=sys.stderr)
            sys.exit(1)

        action = sys.argv[2].lower()
        prio = sys.argv[3].upper() if len(sys.argv) > 3 else "STANDARD"

        if action not in ACTION_SUBTYPE or prio not in PRIOS:
            print("Errore: Azione o priorita' non validi.", file=sys.stderr)
            sys.exit(1)

        # Scrive il comando sulla FIFO
        try:
            fd = os.open(FIFO_PATH, os.O_WRONLY | os.O_NONBLOCK)
            with os.fdopen(fd, "w") as fifo:
                fifo.write(f"{action} {prio}\n")
        except OSError as e:
            no_pipe = errno.ENOENT # Il file non esiste
            no_reader = errno.ENXIO # Il lettore non c'e' (quindi demone non attivo)
            if e.errno in (no_pipe, no_reader): 
                print("Errore: Il servizio PTT in background non e' attivo. Avvialo con 'start-service'.", file=sys.stderr)
                sys.exit(4)
            raise  e
    else:
        print(f"Modalita' '{mode}' sconosciuta.", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()