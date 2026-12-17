""" 
    freeswitch_esl.py
    Descrizione: contiene le funzioni che il server PTT utilizza per comunicare con freeSWITCH.
"""
import socket
import time
import json
from server_config import FS_HOST, FS_PORT, FS_PASSWORD, FS_TIMEOUT, CONFERENCE_NAME

class FreeSwitch:
    """
        Gestisce la connessione TCP permanente (ESL) verso FreeSWITCH con autoriconnessione.
    """
    
    def __init__(self):
        self.sock = None

    # Funzioni per instaurare la connessione e inviare i comandi 

    @staticmethod
    def read_until_blank_line(s) -> bytes:
        """
            Legge l'intestazione ESL fino alla doppia riga vuota (\\n\\n).
            Crea un ciclo che continua ad accumulare byte finche' non intercetta b"\n\n".
        """
        buf = b"" # Stringa di byte vuota (b significa oggetto di tipo byte)
        while b"\n\n" not in buf:
            chunk = s.recv(512)
            if not chunk:
                raise ConnectionError("FreeSWITCH ha chiuso la connessione.")
            buf += chunk
        return buf

    def single_connect(self):
        """
            Utilizzata per procedere con connessione e autenticazione TCP.
            
            Banner:
                Content-Type: auth/request\n
                \n

            Risposta all'autenticazione:
                Content-Type: command/reply\n
                Reply-Text: +OK accepted\n
                \n
        """
        s = socket.create_connection((FS_HOST, FS_PORT), timeout=FS_TIMEOUT)
        try:
            self.read_until_blank_line(s)  # Banner
            s.sendall(f"auth {FS_PASSWORD}\n\n".encode())
            risposta = self.read_until_blank_line(s).decode(errors="replace").lower() # Risposta all'autenticazione
            if "reply/ok" not in risposta and "+ok accepted" not in risposta:
                raise ConnectionError("Autenticazione ESL fallita.")
        except Exception:
            s.close()
            raise
        self.sock = s

    def connect_forever(self):
        """
            Si tratta di un ciclo di protezione per riconnettersi ogni 2 secondi in caso di caduta.
        """
        while True:
            try:
                self.single_connect()
                print("[OK] Connessione TCP a FreeSWITCH stabilita.")
                return # Esce dal ciclo
            except (OSError, ConnectionError) as e:
                print(f"[FS] Connessione fallita ({e}), riprovo tra 2 secondi...")
                time.sleep(2)

    def close(self):
        if self.sock:
            try: self.sock.close()
            except OSError: pass
            self.sock = None

    def execute_api_command(self, cmd: str) -> str:
        """
        Scompone la risposta leggendo il Content-Length.
        Esempio di risposta a un comando api:
            Content-Type: api/response\n
            Content-Length: 13\n
            \n
            +OK muted ...
        """
        self.sock.sendall(f"api {cmd}\n\n".encode())
        buf = self.read_until_blank_line(self.sock)
        header, _, body = buf.partition(b"\n\n")
        
        content_length = 0
        for line in header.decode(errors="replace").splitlines(): # errors="replace" sostiusice caratteri strani
            if line.lower().startswith("content-length:"):
                content_length = int(line.split(":", 1)[1].strip())
              
        while len(body) < content_length: # Continua a ricevere byte finche' non raggiunge la lunghezza di content_length
            # min(content_length - len(body) --> Calcola quanti byte mancano per finire il messaggio
            chunk = self.sock.recv(min(content_length - len(body), 4096))
            if not chunk:
                raise ConnectionError("Risposta FreeSWITCH troncata.")
            body += chunk
        return body[:content_length].decode(errors="replace")

    def api(self, comando: str) -> str:
        """
            Esegue un comando API e si riconnette al volo se la socket è interrotta.
        """
        try:
            if self.sock is None: raise ConnectionError("Non connesso.")
            return self.execute_api_command(comando)
        except (OSError, ConnectionError):
            self.close()
            self.single_connect()
            return self.execute_api_command(comando)


# Funzioni per interpretare i dati ricevuti da FS

def get_conference_members(raw_json: str):
    """
        Trasforma l'output di 'conference <nome> json_list' in una lista di dizionari Python.
    """
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return []

    conferences = data if isinstance(data, list) else [data]
    members = []
    for conf in conferences:
        if not isinstance(conf, dict): continue
        if conf.get("conference_name", CONFERENCE_NAME) != CONFERENCE_NAME: continue
        for m in conf.get("members", []):
            members.append({
                "id": str(m["id"]),
                "uuid": m["uuid"],
                "number": str(m.get("caller_id_number", "")),
                "flags": m.get("flags", {}),
            })
    return members

def has_microphone(flags: dict) -> bool:
    return bool(flags.get("can_speak", False)) # True se l'utente ha il flag 'can_speak' attivo (microfono aperto).

def check_member(members, operator):
    return next((m for m in members if m["number"] == operator), None) #  Cerca l'operatore (tramite caller_id_number) dentro la conferenza.

def get_rtp_ssrc(fs, uuid_channel: str, fallback_number: str) -> int:
    """
        Legge da FreeSWITCH l'ID SSRC associato al flusso audio del client.
    """
    try:
        ssrc_str = fs.api(f"uuid_getvar {uuid_channel} rtp_use_ssrc").strip()
        if ssrc_str.isdigit(): return int(ssrc_str)
    except Exception:
        pass
    try: return int(fallback_number) + 10000 # Eventualmente genero un ID SSRC fittizio per non bloccare la simulazione
    except ValueError: return 10000