#!/usr/bin/env python3
"""
    ptt_trace.py - Condiviso da client e server.

    Descrizione: buffer utilizzato per salvare, temporaneamente in memoria RAM, i timestamp. Questi verrano poi scritti su disco ogni "n" secondi da un thread dedicato.
    Adotta uno schema produttore-consumatore
    Scopo: Non rallentare le misurazioni con continue scritture dei timestamp su disco.

    Formato di ogni riga:  ts_ns|componente|punto|request_id|extra
"""
import atexit
import threading
import time
from pathlib import Path


class TraceBuffer:
    def __init__(self, path, componente, flush_time=0.2):
        """ 
            path: percorso del file su disco in cui il buffer scrive le tracce.
            componente: etichetta "server" o "client" per capire da dove arriva il log
        """
        self.path = Path(path)
        self.componente = componente

        self.path.parent.mkdir(parents=True, exist_ok=True) # Crea la cartella dei log se non esiste sul disco

        """ 
            buf: buffer in memoria RAM usato per memorizzare temporaneamente le tracce
            lock_buf: lucchetto per la scrittura nel buffer
            lock_disco: lucchetto per la scrittura su disco
            stop: usata per controllare il thread
            interval: intervallo di tempo da una copia buffer-disco e un'altra
            thread: thread in background per la copia su disco ogni "interval" secondi

            In caso di chisuura improvvisa del programma, grazie ad atexit, viene eseguita la funzione close che 
            spegne il thread in background e scrive gli ultimi log del buffer su disco
        """
        self.buf = []
        self.lock_buf = threading.Lock()   
        self.lock_disco = threading.Lock()

        self.stop = threading.Event()
        self.interval = flush_time
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        
        atexit.register(self.close)

    """
        Produttore: prende i dati di un evento e li scrive in RAM. 
        checkpoint: punto del flusso degli eventi in cui avviene l'evento che stiamo memorizzando
        rid: codice identificativo della richiesta
        extra: eventuali note aggiuntive, i cui caratteri speciali vengono sostituiti per non rompere la formattazione.
    """
    def add(self, checkpoint, rid, extra="", ts_ns=None):
        if ts_ns is None:
            ts_ns = time.time_ns() # Se ts_ns e' None, usa l'istante corrente

        extra = str(extra).replace("|", "/").replace("\n", " ")
        riga = f"{ts_ns}|{self.componente}|{checkpoint}|{rid}|{extra}\n"

        with self.lock_buf:
            self.buf.append(riga)

    """
        Consumatore: copia le righe di log dalla RAM su disco e svuota il buffer. 
        Se dopo "flush_time" non ci sono righe da copiare non fa nulla. Altrimenti aggiunge le righe in modalita' "append" (a).
    """
    def flush(self):
        with self.lock_buf:
            righe, self.buf = self.buf, []
        if not righe:
            return
        
        with self.lock_disco:
            try:
                with self.path.open("a") as f:
                    for riga in righe:
                        f.write(riga)
            except OSError as e:
                print(f"[TRACE] scrittura su {self.path} fallita: {e}")

    def loop(self):
        while True:
            stop_received = self.stop.wait(self.interval)
            if stop_received:
                break
            self.flush()

    def close(self):
        """ Avvia il segnale di stop per interrompere il loop ed esegue l'ultimo flush """
        self.stop.set() 
        self.flush()