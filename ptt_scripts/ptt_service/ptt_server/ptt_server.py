#!/usr/bin/env python3
""" 
    ptt_server.py
    Descrizione: modulo principale del Server PTT; gestisce il Floor Control. 
    Invocato all'avvio del container ptt_server.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import socket
import struct
import threading
import time
import signal

from common.constants import (
    CAUSE_BUSY, CAUSE_SERVER_ERROR, REVOKE_PREEMPTED, CAUSE_OTHER, MSG_REQUEST, MSG_RELEASE, make_rid
)
from common import packets
from common.ptt_trace import TraceBuffer
from server_config import (
    LISTEN_PORT, OPERATORS_DB, LOG_FILE, TRACE_DIR, PRIORITY_STATIC, CONFERENCE_NAME
)
from freeswitch_esl import FreeSwitch, get_conference_members, check_member, has_microphone, get_rtp_ssrc


SO_TIMESTAMPNS = 35   # timestamp di ricezione preso dal kernel (stesso orologio di time.time_ns)

TOKEN_CACHE = {}
LOCK = threading.Lock()
TRACE = None

def empty_state():
    return {
        "speaker_number": None, "speaker_member_id": None,
        "effective_priority": 0, "client_ip": None, "client_port": None,
    }

FLOOR = empty_state()


# Funzione di supporto: TRACCIAMENTO

def trace (checkpoint, rid, extra="", ts_ns=None) -> None:
    if TRACE is not None:
        TRACE.add(checkpoint, rid, extra, ts_ns)


# Funzioni di supporto: INVIO

def send(sock, ip, port, pkt, rid, result, checkpoint="T6_risposta"):
    if rid is not None: trace(checkpoint, rid, f"esito={result}")
    sock.sendto(pkt, (ip, port))

def send_floor_granted(sock, ip, port, audio_ssrc, priority_val, t1, rid=None, result="GRANTED"):
    send(sock, ip, port, packets.build_floor_granted(audio_ssrc, priority_val, t1), rid, result)

def send_floor_denied(sock, ip, port, cause_val, priority_val, t1, rid=None, result="DENIED"):
    send(sock, ip, port, packets.build_floor_denied(cause_val,priority_val, t1), rid, f"{result};causa={cause_val}")

def send_floor_revoked(sock, ip, port, t1, rid=None, cause_val=REVOKE_PREEMPTED):
    send(sock, ip, port, packets.build_floor_revoked(t1, cause_val), rid, f"REVOKED;causa={cause_val}", checkpoint="T6_revoke_inviato")

def send_floor_ack(sock, ip, port, msg_type, t1, rid=None):
    send(sock, ip, port, packets.build_floor_ack(msg_type, t1), rid, "ACK")


# Funzioni di supporto per i LOG

def now_iso() -> str:
    """
        Genera un timestamp ISO 8601 con i millisecondi
    """
    timestamp_tot = time.time() # Orario Unix attuale (es. 1718293849.123456)
    tempo_local = time.localtime(timestamp_tot) 
    date_hour_standard = time.strftime("%Y-%m-%dT%H:%M:%S", tempo_local)
    fraction_of_second = timestamp_tot % 1 # Prendo i decimali dopo la virgola
    ms = int(fraction_of_second * 1000) # Converto la frazione in millisecondi (es. 0.123456 * 1000 = 123.456 -> 123)
    final_str = f"{date_hour_standard}.{ms:03d}" # Uniamo; :03d --> Il numero occupa 3 cifre
    return final_str

def log_event(ts, action, operator, status, message) -> None:
    """
        Registra gli eventi sul disco
    """
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a") as f:
            f.write(f"{ts}|{action}|{operator}|{status}|{message}\n")
    except OSError as e:
        print(f"[WARN] Log non scrivibile: {e}")


# Funzione di supporto: LOADER (per velocizzare la lettura di operators.conf)

def preload_operators_to_ram() -> None:
    """
        Legge operators.conf all'avvio del server e lo trasfroma in un dizionario che carica in memoria,
        in questo modo l'accesso e' piu' veloce.
        Il risultato finale di TOKEN_CACHE sara':
        {
            '2001': {'role': 'DISPATCHER', 'priority': 30},
            '2002': {'role': 'SUPERVISOR', 'priority': 20},
            '2003': {'role': 'AGENT',      'priority': 10},
            '2004': {'role': 'AGENT',      'priority': 10}
        }
    """
    if not OPERATORS_DB.exists():
        print(f"[WARN] {OPERATORS_DB} non trovato: nessun operatore autorizzato.")
        return
    for raw_line in OPERATORS_DB.read_text().splitlines():
        raw_line = raw_line.strip()
        if not raw_line or raw_line.startswith("#"): continue
        parts = raw_line.split(":")
        if len(parts) >= 2:
            number = parts[0].strip()
            role = parts[1].strip().upper()
            TOKEN_CACHE[number] = {"role": role, "priority": PRIORITY_STATIC.get(role, 10)}
    print(f"RAM Inizializzata: {len(TOKEN_CACHE)} operatori autorizzati.")


# Logica di controllo

def handle_request(fs, udp, operator, user_profile, prio, ip, port, t1, rid, ts):
    global FLOOR
    prio = prio if  prio in(0, 15, 100) else 0
    effective = user_profile["priority"] + prio
    role = user_profile["role"]

    trace("T3_inizio", rid)
    members = get_conference_members(fs.api(f"conference {CONFERENCE_NAME} json_list"))
    trace("T4_lista_letta", rid)

    current_requester = check_member(members, operator)
    if current_requester is None:
        send_floor_denied(udp, ip, port, CAUSE_SERVER_ERROR, 0, t1, rid, "DENIED_NON_IN_CONFERENZA")
        return

    # Sanity Check: se c'e' uno speaker registrato, verifico che esista davvero ancora in conferenza
    if FLOOR["speaker_member_id"] is not None:
        corrente = next((m for m in members if m["id"] == FLOOR["speaker_member_id"]), None)
        if corrente is None or not has_microphone(corrente["flags"]):
            print("[SANITY_CHECK] Rilevato speaker fantasma o disconnesso. Reset del canale.")
            FLOOR = empty_state()

    speaker = FLOOR["speaker_number"]

    # Canale libero oppure l'utente che chiede sta gia' parlando
    if speaker is None or speaker == operator:
        if not has_microphone(current_requester["flags"]):
            fs.api(f"conference {CONFERENCE_NAME} unmute {current_requester['id']} quiet")
            trace("T5_unmute_fatto", rid)
        audio_ssrc = get_rtp_ssrc(fs, current_requester["uuid"], operator)
        trace("T5b_ssrc_letto", rid)

        FLOOR.update({"speaker_number": operator, "speaker_member_id": current_requester["id"], "effective_priority": effective, "client_ip": ip, "client_port": port})
        status = "GRANTED" if speaker is None else "PRIORITY_UPDATE"
        log_event(ts, "request", operator, status, f"Role:{role}|Prio:{effective}")
        if speaker is None:
            print(f"FLOOR GRANTED -> Turno assegnato a {operator} | Ruolo: {role} | Prio Effettiva: {effective}", flush=True)
        else:
            print(f"PRIORITY UPDATE -> {operator} aggiorna la sua priorità a {effective}", flush=True)
        send_floor_granted(udp, ip, port, audio_ssrc, effective, t1, rid, status)
        return

    # Canale occupato
    current_prio = FLOOR["effective_priority"]
    if effective > current_prio: # Preemptio
        fs.api(f"conference {CONFERENCE_NAME} mute {FLOOR['speaker_member_id']} quiet")
        trace("T4b_mute_precedente", rid)
        send_floor_revoked(udp, FLOOR["client_ip"], FLOOR["client_port"], t1, rid)

        fs.api(f"conference {CONFERENCE_NAME} unmute {current_requester['id']} quiet")
        trace("T5_unmute_fatto", rid)
        audio_ssrc = get_rtp_ssrc(fs, current_requester["uuid"], operator)
        trace("T5b_ssrc_letto", rid)

        FLOOR.update({"speaker_number": operator, "speaker_member_id": current_requester["id"], "effective_priority": effective, "client_ip": ip, "client_port": port})
        log_event(ts, "request", operator, "PREEMPTED_GRANT", f"Scalzato {speaker}")
        print(f"FLOOR PREEMPTION -> L'utente {operator} (Prio: {effective}) SCALZA lo speaker corrente {speaker} (Prio vecchio: {current_prio})!", flush=True)
        send_floor_granted(udp, ip, port, audio_ssrc, effective, t1, rid, "PREEMPTED_GRANT")
    else:
        log_event(ts, "request", operator, "DENIED_BUSY", f"Contesa fallita contro Prio {current_prio}")
        print(f"FLOOR DENIED -> Richiesta rifiutata per {operator} (Prio: {effective}). Canale occupato da {speaker} (Prio attuale: {current_prio})", flush=True)
        send_floor_denied(udp, ip, port, CAUSE_BUSY, current_prio, t1, rid, "DENIED_BUSY")

def handle_release(fs, udp, operator, ip, port, t1, rid, ts, ack_required):
    global FLOOR
    trace("T3_inizio", rid)
    members = get_conference_members(fs.api(f"conference {CONFERENCE_NAME} json_list"))
    trace("T4_lista_letta", rid)
 
    current_release = check_member(members, operator)
    if current_release is None:
        send_floor_denied(udp, ip, port, CAUSE_SERVER_ERROR, 0, t1, rid, "DENIED_NON_IN_CONFERENZA")
        return
 
    if has_microphone(current_release["flags"]):
        fs.api(f"conference {CONFERENCE_NAME} mute {current_release['id']} quiet")
        trace("T5_mute_fatto", rid)
 
    if FLOOR["speaker_number"] == operator:
        FLOOR = empty_state()
        log_event(ts, "release", operator, "RELEASED", "")
        print(f"FLOOR RELEASED -> {operator} ha rilasciato il turno.")
    else:
        log_event(ts, "release", operator, "RELEASE_IGNORED", "non era lo speaker")
 
    if ack_required:
        send_floor_ack(udp, ip, port, MSG_RELEASE, t1, rid)



def handle_packet(data, source_ip, source_port, t1_r, fs, udp, t_kernel=None):
    """ 
        Funzione eseguita da un thread per la gestione di un pacchetto UDP ricevuto dal client
    """
    rid = None
    try:
        pkt = packets.decode_client_packet(data)
        if pkt is None:
            return

        action = "request" if pkt["msg_type"] == MSG_REQUEST else "release"
        operator = str(pkt["ssrc"])
        rid = make_rid(pkt["ssrc"], pkt["t0"])
        if t_kernel is not None:
            trace("T1k_kernel", rid, "", t_kernel)   # arrivo del pacchetto nel kernel del server
        trace("T1_ricezione", rid, f"azione={action}", t1_r)

        user_profile = TOKEN_CACHE.get(operator)
        if user_profile is None:
            send_floor_denied(udp, source_ip, source_port, CAUSE_OTHER, 0, t1_r, rid, "DENIED_NON_AUTORIZZATO")
            return
        trace("T2_verificato", rid)

        with LOCK:
            ts = now_iso() # timestamp
            if action == "request":
                handle_request(fs, udp, operator, user_profile, pkt["prio"], source_ip, source_port, t1_r, rid, ts)
            else:
                handle_release(fs, udp, operator, source_ip, source_port, t1_r, rid, ts, pkt["ack_richiesto"])
    except Exception as e:
        print(f"Errore server: {e!r}")
        try: send_floor_denied(udp, source_ip, source_port, CAUSE_SERVER_ERROR, 0, t1_r, rid, "DENIED_ERRORE_SERVER")
        except Exception: pass


def main() -> None:
    """ 
        Eseguire "docker stop" significa inivare al programma il segnale SIGTERM. Quando questo viene catturato, viene poi
        invocato sys.exit(0), consentendo al programma di eseguire il finally.

        Crea una socket e rimane in ascolto dei pacchetti da parte del client. 
        La gestione di ciascun pacchetto è affidata a un thread distinto. In questo modo il processo principale torna in ascolto.
    """
    global TRACE

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    preload_operators_to_ram()
    
    TRACE = TraceBuffer(TRACE_DIR / "server.log", "server") # Per memorizzare i log
    
    fs = FreeSwitch()
    fs.connect_forever()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1) # SO_REUSEADDR permette di riavviare subito il server senza attendere il rilascio della porta
    sock.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMPNS, 1)
    sock.bind(("0.0.0.0", LISTEN_PORT))
    print(f"Server PTT attivo su UDP/{LISTEN_PORT}")

    try:
        while True: 
            data, anc, _, (source_ip, source_port) = sock.recvmsg(1024, socket.CMSG_SPACE(16))
            t1_r = time.time_ns() # Segna l'istante in cui arriva un pacchetto UDP
            """ Prende il pacchetto e lo affida a un thread asincrono "usa-e-getta" in backgound
            e torna su sock.recvfrom(1024) pronto ad intercettare il pacchetto successivo """
            t_kernel = None
            for level, ctype, cdata in anc:
                if level == socket.SOL_SOCKET and ctype == SO_TIMESTAMPNS:
                    sec, nsec = struct.unpack("ll", cdata[:16])
                    t_kernel = sec * 1_000_000_000 + nsec
            threading.Thread(target=handle_packet, args=(data, source_ip, source_port, t1_r, fs, sock, t_kernel), daemon=True).start()
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()
        fs.close()
        TRACE.close()

if __name__ == "__main__":
    main()