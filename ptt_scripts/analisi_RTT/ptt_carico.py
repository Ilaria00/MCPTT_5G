#!/usr/bin/env python3

"""
ptt_carico.py: genera il traffico di prova e salva le tracce in results/<nome_cartella_test>/

Uso:  python3 ptt_carico.py <normal|random|stress> [cicli]
    - normal: confronto tra tipi, default 50 cicli, sequenza controllata e bilanciata, un UE alla volta
    - random: tempo speso nelle diverse fasi con carico basso, default 200 cicli, 4 UE in parallelo, comandi/priorita'/pause casuali
    - stress: tempo speso nelle diverse fasi con carico alto, default 100 cicli, 4 UE che inviano nello stesso istante, priorita' casuali

I 4 UE devono essere gia' in conferenza, quindi con i demoni PTT gia' attivi.

Ogni UE invia il comando successivo solo dopo aver ricevuto la risposta al precedente per evitare il problema del PENDING
Il parallelismo e' solo tra UE diversi, mai tra comandi dello stesso UE.
"""

import queue 
import random
import subprocess
import sys
import threading
import time
from pathlib import Path
from datetime import datetime

UES = {1: "nr_ue1", 2: "nr_ue2", 3: "nr_ue3", 4: "nr_ue4"}  
SERVER = "ptt_server" # Nome del container
CLIENT_TRACE_DIR = "/opt/ptt/ptt_service/ptt_client/traces"
SERVER_TRACE = "/opt/ptt/ptt_service/ptt_server/traces/server.log"
DAEMON_OUT = "/tmp/ptt_start.log" 
FIFO = "/tmp/ptt_cmd.fifo"
PRIOS = ["STANDARD", "IMMINENT_PERIL", "EMERGENCY"]
WARMUP = 3 # Cicli iniziali scartati dall'analisi
TIMEOUT = 3.0 # Secondi di attesa massima per una risposta


class UE:
    """
        Viene creato un canale (per ogni terminale) verso il demone PTT per mandare piu' comandi 
        (e leggere le risposte) ed evitare ogni volta di avviare un nuovo processo
    """

    def __init__(self, n):
        self.name = UES[n]
        self.q = queue.Queue() # Per raccogliere le risposte
        self.canale_invio = subprocess.Popen(["docker", "exec", "-i", self.name, "sh", "-c", f"cat > {FIFO}"], stdin=subprocess.PIPE, text=True, bufsize=1) # Canale permanente verso il container per trasmettere i comandi 
        self.canale_lettura = subprocess.Popen(["docker", "exec", self.name, "tail", "-n0", "-F", "-s", "0.01", DAEMON_OUT], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) # Canale permanente verso il container per ricevere le risposte
        threading.Thread(target=self.ascolta_risposte, daemon=True).start() # Thread in ascolto che esegue la funzione ascolta_risposte

    def ascolta_risposte(self):
        for line in self.canale_lettura.stdout:
            # risposte dirette a un comando; il REVOKED e' una notifica e non va contato
            if "FLOOR_" in line and "FLOOR_REVOKED" not in line:
                self.q.put(line.strip())

    def cmd(self, text): # Invia un comando e attende la risposta (Per evitare il problema del PENDING)
        while not self.q.empty():
            self.q.get_nowait()
        self.canale_invio.stdin.write(text + "\n")
        self.canale_invio.stdin.flush()
        try:
            return self.q.get(timeout=TIMEOUT) # Attende la risposta per massimo 3 secondi
        except queue.Empty:
            print(f"Nessuna risposta da {self.name} a '{text}'")

    def close(self):
        try:
            self.canale_invio.stdin.close()
        except OSError:
            pass
        subprocess.run(["docker", "exec", self.name, "pkill", "-f", "tail -n0 -F"], capture_output=True)
        self.canale_lettura.terminate()


def progress(i, cycles): # Funzione utile per capire se l'analisi sta procedendo, ogni 25 cicli stampa una notifica sullo schermo
    if (i + 1) % 25 == 0:
        print(f"  ciclo {i + 1}/{cycles}", flush=True)


# Definizione dei tre scenari di test 

def normal(ues, cycles): # Un UE alla volta e ogni ciclo produce una risposta per tipo
    for i in range(cycles): # cycles e' il numero di cicli da eseguire
        a, b = random.sample([3, 4], 2)  # a occupa il canale, b viene rifiutato (stessa priorita')
        u_prioritario = random.choice([1, 2]) # Chi fa la preemption (priorita' maggiore)
        passi = [(a, "request STANDARD"), # Canale libero -> GRANTED
                 (b, "request STANDARD"), # Stessa priorita' -> DENIED (busy)
                 (a, "request STANDARD"), # a e' gia' lo speaker -> aggiornamento priorita'
                 (u_prioritario, "request STANDARD"), # Priorita' maggiore -> GRANTED con preemption (a riceve Revoked)
                 (b, "release"), # b non ha il microfono -> ACK senza microfono
                 (u_prioritario, "release")] # L'utente prioritario ha il microfono -> ACK con microfono
        for utente, comando in passi:
            ues[utente].cmd(comando)
            time.sleep(random.uniform(0.05, 0.3))
        progress(i, cycles)


def random_light(ues, cycles):
    """
        4 UE in parallelo, ognuno con comando e priorita' casuali e pause casuali (0,2-1 s).
        Le sovrapposizioni sul server ci sono, ma sono occasionali
    """
    def esegui_cicli(n):
        for i in range(cycles):
            if random.random() < 0.5:
                ues[n].cmd(f"request {random.choice(PRIOS)}")
            else:
                ues[n].cmd("release")
            time.sleep(random.uniform(0.2, 1.0))
            if n == 1:
                progress(i, cycles)

    threads = [threading.Thread(target=esegui_cicli, args=(n,)) for n in ues]
    for t in threads: t.start() # Avvia 4 thread paralleli
    for t in threads: t.join()  


def stress(ues, cycles):
    """
        4 UE in parallelo, prima tutti request (priorita' casuale), poi tutti release.
        Tutti gli UE inviano nello stesso istante. Ciascuno attende la propria risposta.
    """
    for i in range(cycles):
        for tipo_comando in ("request", "release"):
            barrier = threading.Barrier(len(ues)) # Sincronizza i thread affinche' tutti gli UE inviino il comando nello stesso istante

            def invio_simultaneo(ue):
                if tipo_comando == "request":
                    comando = f"request {random.choice(PRIOS)}"
                else:
                    comando = "release"
                barrier.wait()
                ue.cmd(comando)

            threads = [threading.Thread(target=invio_simultaneo, args=(u,)) for u in ues.values()]
            for t in threads: t.start()
            for t in threads: t.join()

        progress(i, cycles)


MODI = {"normal": (normal, 50), "random": (random_light, 200), "stress": (stress, 100)}


def save(container, path, dest): # Funzione utilizzata per leggere i log lato client e lato server
    r = subprocess.run(["docker", "exec", container, "cat", path], capture_output=True, text=True)
    dest.write_text(r.stdout)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in MODI:
        sys.exit("Errore: modalita' non valida. Usa: normal, random o stress")
    run, default_cycles = MODI[mode]
    cycles = int(sys.argv[2]) if len(sys.argv) > 2 else default_cycles
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = Path("results") / f"{mode}_{timestamp}"

    ues = {n: UE(n) for n in UES}
    time.sleep(1)
    try:
        for ue in ues.values():
            ue.cmd("release")            
        run(ues, WARMUP) # Per scartare il warm-up dall'analisi
        start_ns = time.time_ns() # Salva l'istante di inizio del test in modo da filtrare solo i log della prova
        print(f"[{mode}] {cycles} cicli")
        run(ues, cycles)
        time.sleep(1) 

        out.mkdir(parents=True, exist_ok=True)
        (out / "start_ns.txt").write_text(str(start_ns))
        for n, c in UES.items():
            file_log = f"client_200{n}.log"
            save(c, f"{CLIENT_TRACE_DIR}/{file_log}", out / file_log)
        save(SERVER, SERVER_TRACE, out / "server.log")
    finally:
        for ue in ues.values():
            ue.close() # Chiude i canali


if __name__ == "__main__":
    main()