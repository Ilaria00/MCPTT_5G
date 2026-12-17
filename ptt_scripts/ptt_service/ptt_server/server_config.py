"""
    server_config.py - Configurazione locale del server
"""

import os
from pathlib import Path
from common.constants import DEFAULT_PORT

# PERCORSI E FILE DI SISTEMA
CONFERENCE_NAME = "riunione"
LISTEN_PORT = DEFAULT_PORT
SCRIPT_DIR = Path(__file__).parent.resolve()
OPERATORS_DB = SCRIPT_DIR / "operators.conf"
LOG_FILE =Path("/var/log/ptt/floor_events.log")
TRACE_DIR = SCRIPT_DIR / "traces"

# CONFIGURAZIONE FREESWITCH (TCP ESL)
FS_HOST = "172.22.0.50"
FS_PORT = 8021
FS_PASSWORD = "ClueCon"
FS_TIMEOUT = 5.0

# PRIORITA' STATICA
PRIORITY_STATIC = {"DISPATCHER": 30, "SUPERVISOR": 20, "AGENT": 10}