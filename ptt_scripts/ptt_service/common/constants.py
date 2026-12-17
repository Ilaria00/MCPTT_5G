"""
    constants.py - Condiviso da client e server.
    Descrizione: elenca i valori dei parametri necessari per lo scambio di pacchetti RTCP utilizzati sia dal client sia dal server
"""

# RETE
DEFAULT_PORT = 9999          # Porta UDP del Floor Control Server
SSRC_SERVER = 8888           # SSRC cdel server
RTCP_PT_APP = 204            # Payload type RTCP "APP"
MCPT_NAME = b"MCPT"          # Campo "name" dell'header RTCP APP

# TIPI DI MESSAGGIO che il CLIENT invia al SERVER (TS 24.380)
MSG_REQUEST, MSG_RELEASE = 0, 4
FLAG_ACK_REQ = 0x10
SUBTYPE_RELEASE_ACK = MSG_RELEASE | FLAG_ACK_REQ   # 20

# DIZIONARIO tipo_subtype: testo
ACTION_SUBTYPE = {"request": MSG_REQUEST, "release": SUBTYPE_RELEASE_ACK}

# TIPI DI MESSAGGIO che il SERVER invia al CLIENT (TS 24.380)
SRV_GRANTED, SRV_DENIED, SRV_REVOKED, SRV_ACK = 1, 3, 6, 10

# PRIORITA' STATICHE (dichiarate dal client e le sole accettate dal server)
PRIOS = {"STANDARD": 0, "IMMINENT_PERIL": 15, "EMERGENCY": 100}

# CAUSE DI RIFIUTO (Floor Deny) E REVOCA (Floor Revoke)
CAUSE_BUSY = 1            # Canale occupato da un altro client
CAUSE_SERVER_ERROR = 2    # Errore interno del Floor Control Server
CAUSE_OTHER = 255         # Operatore sconosciuto o violazione policy locale
REVOKE_PREEMPTED = 4      # Turno revocato da utente prioritario

# SORGENTE DEGLI ACK
SOURCE_CONTROLLING = 2  

# DURATA "INFINITA" nel Floor Granted
DURATION_INFINITE = 65535

# TESTI PER AVERE UN OUTPUT LEGGIBILE (usati dal client)
CAUSES_DENIED = {
    CAUSE_BUSY: "Canale Occupato", CAUSE_SERVER_ERROR: "Errore interno server",
    3: "Unico partecipante", 4: "Timer T9 non scaduto", 5: "Solo ricezione",
    6: "Risorse non disponibili", 7: "Coda piena", CAUSE_OTHER: "Altro motivo (policy server)",
}
REASONS_REVOKED = {1: "Solo un client", 2: "Tempo massimo", REVOKE_PREEMPTED: "Pre-empted (Scalzato!)"}
SOURCES_ACK = {0: "Floor participant", 1: "Participating function", SOURCE_CONTROLLING: "Controlling function",
               3: "Non-controlling function"}
NAMES_ACK = {0: "Floor Request", 1: "Floor Granted", 3: "Floor Deny", MSG_RELEASE: "Floor Release", 6: "Floor Revoke"}


def make_rid(ssrc: int, t0_ns: int) -> str:
    """
        Request ID usato per correlare le tracce di client e server. 
        Viene sempre costruito usando questa funzione, sia lato client che lato server.
    """
    return f"{int(ssrc)}-{int(t0_ns)}"
