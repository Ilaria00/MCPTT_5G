"""
    client_config.py
    Descrizione: configurazione locale del client.
"""

import os
from pathlib import Path
from common.constants import DEFAULT_PORT

SCRIPT_DIR = Path(__file__).parent.resolve()

# Named pipe: il comando "cmd" scrive qui e il demone legge da qui
FIFO_PATH = "/tmp/ptt_cmd.fifo"

# Cartella per le tracce dei tempi
TRACE_DIR = SCRIPT_DIR / "traces"

DEFAULT_IFACE = "uesimtun0"
DEFAULT_SERVER_HOST = "172.22.0.51"
DEFAULT_SERVER_PORT = DEFAULT_PORT

# Vocabolario container Docker --> numero utente
DEFAULT_USERS = {"nr_ue1": "2001", "nr_ue2": "2002", "nr_ue3": "2003", "nr_ue4": "2004"}

#  Esiti per cui calcolare l'RTT
EXPECTED_RESULTS = {"GRANTED", "DENIED", "ACK"}