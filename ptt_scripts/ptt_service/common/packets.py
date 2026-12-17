""" 
    packets.py - Condiviso da client e server.
    Descrizione: costruisce e decodifica i pacchetti RTCP 3GPP (MCPTT)
    Struttura pacchetto (header 8 byte + payload):
        byte0 = 0x80 | subtype | PT=204 | length (parole da 4 byte - 1) | SSRC
        payload = "MCPT" + blocchi + timestamp a 8 byte
"""

import struct
from common.constants import (
    SSRC_SERVER, SOURCE_CONTROLLING, REVOKE_PREEMPTED, RTCP_PT_APP, MCPT_NAME,
    MSG_REQUEST, MSG_RELEASE, SUBTYPE_RELEASE_ACK, DURATION_INFINITE,
    SRV_GRANTED, SRV_DENIED, SRV_REVOKED, SRV_ACK,
)


def compose_packet(subtype: int, ssrc: int, blocchi: bytes, ts_ns: int) -> bytes:
    """ Costruisce il pacchetto con l'header RTCP, nome MCPT, i blocchi e il timestamp """
    payload = MCPT_NAME + blocchi + struct.pack("!Q", ts_ns) #!: formato Big Endian; Q: unsigned long long (numero intero a 8 byte non negativo)
    total = 8 + len(payload)
    if total % 4 != 0:
        raise ValueError(f"Pacchetto non allineato a 32 bit")
    header = struct.pack("!BBHI", 0x80 | (subtype & 0x1F), RTCP_PT_APP, total // 4 - 1, ssrc & 0xFFFFFFFF)
    """ 
        B: Unsigned Byte (8 bit); H: Unsigned Short (2 byt); I: Unsigned Int (4 byte)

        (subtype & 0x1F): serve ad isolare i 5 bit di destra che rappresentno il subtype;
        se il subtype dovesse superare i 5 bit, quelli in piu'a sinistra verrebbero azzerati

        0x80 | (subtype & 0x1F): i primi 3 bit devono essere 100, cioe' versione=2 e padding=0

        total // 4 - 1: lo standard 3GPP dice che la lunghezza deve essere uguale al numero di parole (4 byte)-1

        ssrc & 0xFFFFFFFF: forza il valore a 32 bit
    """
    return header + payload


# build usate lato CLIENT - decode usato lato SERVER

def build_request(ssrc: int, prio_val: int, t0_ns: int) -> bytes:
    """ 
        Floor Request
        blocchi: blocco priorita' + blocco User ID (URI SIP, paddato a 32 bit)
    """
    priority_block = struct.pack("!BBBB", 0, 2, prio_val, 0)
    user_uri = f"sip:{ssrc}@mcptt.local".encode("utf-8")
    userid_block = struct.pack("!BB", 6, len(user_uri)) + user_uri
    while len(userid_block) % 4 != 0:
        userid_block += b"\x00" # Padding
    return compose_packet(MSG_REQUEST, ssrc, priority_block + userid_block, t0_ns)


def build_release(ssrc: int, t0_ns: int, ack_required: bool = True) -> bytes:
    """ 
        Floor Release
        Non ha blocchi (infatti passiamo ' b"" ' cioe' una stringa di byte vuota), richeide l'ACK di default
        """
    subtype = SUBTYPE_RELEASE_ACK if ack_required else MSG_RELEASE
    return compose_packet(subtype, ssrc, b"", t0_ns)


def decode_client_packet(data: bytes):
    """ 
        Usato dal server; 
        ritorna un dict (con chiavi: msg_type, ack_richiesto, ssrc, prio, t0) oppure None se il pacchetto va scartato
    """
    if len(data) < 20:
        return None
    byte0, ptype, length, ssrc, name = struct.unpack("!BBHI4s", data[:12]) # 4s: legge 4 byte consecutivi come stringa binaria
    if ptype != RTCP_PT_APP or name != MCPT_NAME:
        return None
    subtype = byte0 & 0x1F
    msg_type = subtype & 0x0F
    if msg_type not in (MSG_REQUEST, MSG_RELEASE):
        return None
    prio = 0
    if msg_type == MSG_REQUEST:
        if len(data) < 24:
            return None
        prio = data[14]
    t0, = struct.unpack("!Q", data[-8:])
    ack = False
    if (subtype & 0x10) == 0x10:
        ack = True
    return {"msg_type": msg_type, "ack_richiesto": ack, "ssrc": ssrc, "prio": prio, "t0": t0}


# buld usate lato SERVER - decode usato lato CLIENT

def build_floor_granted(audio_ssrc: int, priority_val: int, t_ns: int) -> bytes:
    """ 
        Floor Granted
        blocchi: blocco durata turno + blocco audio ssrc + blocco priorita'
    """
    blocchi = (struct.pack("!BBH", 1, 2, DURATION_INFINITE) + struct.pack("!BBIH", 14, 6, audio_ssrc, 0) + struct.pack("!BBBB", 0, 2, priority_val, 0))       
    return compose_packet(SRV_GRANTED, SSRC_SERVER, blocchi, t_ns)


def build_floor_denied(cause_val: int, priority_val: int, t_ns: int) -> bytes:
    """ 
        Floor Deny
        blocchi: blocco reject cause + blocco priority
    """
    blocchi = (struct.pack("!BBH", 2, 2, cause_val) + struct.pack("!BBBB", 0, 2, priority_val, 0))
    return compose_packet(SRV_DENIED, SSRC_SERVER, blocchi, t_ns)


def build_floor_revoked(t_ns: int, cause_val: int = REVOKE_PREEMPTED) -> bytes:
    """ 
        Floor Revoke
        blocchi: blocco reject cause
    """ 
    return compose_packet(SRV_REVOKED, SSRC_SERVER, struct.pack("!BBH", 2, 2, cause_val), t_ns)


def build_floor_ack(msg_type: int, t_ns: int) -> bytes:
    """ 
        Floor Ack
        blocchi: blocco source + blocco message type
    """
    blocchi = (struct.pack("!BBH", 10, 2, SOURCE_CONTROLLING) + struct.pack("!BBBB", 12, 2, msg_type & 0x0F, 0))
    return compose_packet(SRV_ACK, SSRC_SERVER, blocchi, t_ns)


def decode_server_packet(data: bytes):
    """
        Usato dal client;
        Ritorna (nome del messaggio, campi) oppure None se non e' un RTCP valido
    """
    if len(data) < 8 or data[1] != RTCP_PT_APP:
        return None
    subtype = data[0] & 0x0F

    if subtype == SRV_GRANTED:
        _, _, durata = struct.unpack("!BBH", data[12:16])
        _, _, audio_ssrc, _ = struct.unpack("!BBIH", data[16:24])
        _, _, prio, _ = struct.unpack("!BBBB", data[24:28])
        return "GRANTED", {"prio": prio, "durata": durata, "audio_ssrc": audio_ssrc}
    if subtype == SRV_DENIED:
        _, _, causa = struct.unpack("!BBH", data[12:16])
        _, _, prio_corrente, _ = struct.unpack("!BBBB", data[16:20])
        return "DENIED", {"causa": causa, "prio_corrente": prio_corrente}
    if subtype == SRV_REVOKED:
        _, _, causa = struct.unpack("!BBH", data[12:16])
        return "REVOKED", {"causa": causa}
    if subtype == SRV_ACK:
        _, _, source = struct.unpack("!BBH", data[12:16])
        _, _, acked, _ = struct.unpack("!BBBB", data[16:20])
        return "ACK", {"msg": acked & 0x0F, "source": source}
    return "UNKNOWN", {"subtype": subtype}