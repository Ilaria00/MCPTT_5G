#!/usr/bin/env python3

"""
run_scenario_spettrogramma.py - Funzionamento:
    1. Verifica che il server, la conferenza, i demoni PTT e le registrazioni siano pronte.
    2. Legge lo senario e lo esegue. Per ogni passo invia il comando PTT dentro il container dell'UE e annota in events.csv l'istante esatto.
    3. A fine scenario copia i file .wav registrati e i log di server.log, poi scrive meta.json e e invoca analizza_audio_spettrogramma.py che crea due immagini
        - floor.png
        - spettrogrammi.png


Come invocare lo script:
    1. Dalla cartella MCPTT_5G, in quattro terminali (N da 1 a 4): 
        ./ptt_scripts/access_scenarios/join_conference.sh 200N
    2. In un altro terminale:
        cd ptt_scripts/analisi_audio
        python3 run_scenario_spettrogramma.py scenari/06_complesso.scn
    3. A fine scenario, in ogni Linphone: 'terminate' e poi 'quit' (così si chiude il file .wav).
    4. Premere Invio.

Uso:  python3 run_scenario_spettrogramma.py <scenario.scn>
Per rifare solo le immagini:  python3 analizza_audio_spettrogramma.py risultati/<cartella>

"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import analizza_audio_spettrogramma as immagini

TRACES_DIR = Path(os.environ.get("TRACES_DIR", Path(__file__).resolve().parent.parent / "ptt_service" / "ptt_server" / "traces"))
RESULTS_DIR = Path(os.environ.get("RESULTS_DIR", Path(__file__).resolve().parent / "risultati"))
CONF_NAME = os.environ.get("CONFERENCE_NAME", "riunione")  
UTENTI = ["2001", "2002", "2003", "2004"]                   
TONI = {"2001": 1670, "2002": 1130, "2003": 730, "2004": 510}   
PTT_CLIENT = "/opt/ptt/ptt_service/ptt_client/ptt_client.py"   
PRIO = ("STANDARD", "IMMINENT_PERIL", "EMERGENCY")


# Funzio di supporto

def container(utente): # Restituisce il nome del container
    return f"nr_ue{int(utente) - 2000}" 

def docker(nome, *comando): # Esegue un comando nel container
    r = subprocess.run(["docker", "exec", nome, *comando], capture_output=True, text=True)
    return r.returncode, r.stdout.strip() # Ritorna codice di ritorno del rpcoesso e l'output


def errore(msg, codice=1): # Stampa messaggio di errore e termina
    print(f"ERRORE: {msg}", file=sys.stderr)
    sys.exit(codice)


# Lettura ed esecuzione dello scenario + Raccolta dei file

def leggi_scenario(path):
    """ 
    Esempio di un passo dello scenario:
        marca 1) 2003 parla (floor libero)
        2003 request
        attesa 5

    Esempio di valore ritornato da questa funzione:
        [
            ("marca", "1) 2003 parla (floor libero)"),
            ("ptt", "2003", "request", "STANDARD"),
            ("attesa", 5.0)
        ]
    """

    passi = []
    with open(path) as f:
        for n, riga in enumerate(f, start=1):
            parole = riga.split("#")[0].split()
            if not parole: # Se la riga e' un commento vado avanti
                continue
            cmd = parole[0]
            if cmd == "attesa" and len(parole) == 2:
                passi.append(("attesa", float(parole[1])))
            elif cmd == "marca":
                passi.append(("marca", " ".join(parole[1:]).replace(",", " ")))  
            elif cmd in UTENTI and len(parole) in (2, 3) and parole[1] in ("request", "release"):
                prio = parole[2] if len(parole) == 3 else "STANDARD"
                if prio not in PRIO:
                    errore(f"riga {n}: prio '{prio}' non valido")
                passi.append(("ptt", cmd, parole[1], prio))
            else:
                errore(f"riga {n}: istruzione non valida: {riga.strip()}")
    return passi 

def esegui(passi, out):
    """
    Esegue i passi e scrive in events.csv l'istante di ogni comando.
    Riferito all'esempi di prima, in events.csv avremo:
        epoch,user,action,prio
        1700000004.001,mark,mark,1) 2003 parla (floor libero)
        1700000004.002,2003,request,STANDARD
    Per semplicita' anche le etichette "marca" vengono registrate in events.csv, 
    quindi "user" e "action hanno valori di default e in "prio" inseriamo il testo dell'etichetta.
    """

    eventi = ["epoch,user,action,prio"]
    t_start = time.time()
    for p in passi:
        t = time.time()
        if p[0] == "attesa":
            time.sleep(p[1])
        elif p[0] == "marca":
            eventi.append(f"{t},mark,mark,{p[1]}")
        else:
            _, utente, azione, prio = p
            docker(container(utente), "python3", PTT_CLIENT, "cmd", azione, prio)
            eventi.append(f"{t},{utente},{azione},{prio}")
    time.sleep(3)                                          
    (out / "events.csv").write_text("\n".join(eventi) + "\n") # Scrive le righe e salva il file
    return t_start, time.time() # Restituisce il timestamp di inizio e fine del test



def raccogli(out, pos_log): # Copia i file .wav e isola i log dello scenario in server.log
    """ 
         mtime e' un dizionario per associare ad ogni UE l'istante di chiusura del proprio file audio.
         Nel container leggo l'ultima modifica del file .wav, convertito poi in decimale
    """
    mtime = {} 
    for u in UTENTI:
        mtime[u] = float(docker(container(u), "date", "-r", f"/tmp/rx_{u}.wav", "+%s.%N")[1])
        subprocess.run(["docker", "cp", f"{container(u)}:/tmp/rx_{u}.wav", str(out / f"rx_{u}.wav")], capture_output=True)
    with open(TRACES_DIR / "server.log", "rb") as f:
        f.seek(pos_log)
        (out / "server.log").write_bytes(f.read()) # Leggo i log relativi allo scenario
    return mtime


# Cattura dei pacchetti avviando tcpdump in ogni UE
# Serve per verificare la correttezza delle analisi anche con Wireshark
def avvia_cattura():
    for u in UTENTI:
        docker(container(u), "rm", "-f", f"/tmp/cap_{u}.pcap")
        subprocess.run(["docker", "exec", "-d", container(u), "tcpdump", "-i", "uesimtun0", "-U", "-w", f"/tmp/cap_{u}.pcap", "udp"])
    time.sleep(1)                                       

def ferma_cattura(out):
    for u in UTENTI:
        docker(container(u), "pkill", "-INT", "tcpdump")
    time.sleep(1)
    for u in UTENTI:
        subprocess.run(["docker", "cp", f"{container(u)}:/tmp/cap_{u}.pcap", str(out / f"cap_{u}.pcap")], capture_output=True)


# Funzione main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario")
    args = ap.parse_args()

    passi = leggi_scenario(args.scenario)
    nome = Path(args.scenario).stem # Estraggo il nome dello scenario, ad esempio: 06_complesso
    out = RESULTS_DIR / f"{nome}_{datetime.now():%Y%m%d_%H%M%S}"

    input(" Premi Invio per avviare lo scenario ")
    out.mkdir(parents=True)
    pos_log = (TRACES_DIR / "server.log").stat().st_size

    print("\n Scenario in corso ")
    avvia_cattura()
    t_start, t_end = esegui(passi, out)
    ferma_cattura(out)

    input("\n Scenario concluso. In OGNI Linphone invia 'terminate' e 'quit', poi premi Invio ")
    print("\n Raccolta file ")
    mtime = raccogli(out, pos_log)

    # Memorizzare questi metadati mi permette di eseguire buovamente le analisi in un secondo momento
    meta = {"scenario": nome, "t_run_start": t_start, "t_run_end": t_end, "users": UTENTI, "tones": TONI,
            "rx": {u: {"file": f"rx_{u}.wav", "mtime": mtime[u]} for u in UTENTI}}
    (out / "meta.json").write_text(json.dumps(meta, indent=1))

    print("\n Creazione immagini ")
    immagini.crea_grafici(out)


if __name__ == "__main__":
    main()