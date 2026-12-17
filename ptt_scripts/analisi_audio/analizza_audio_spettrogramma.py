#!/usr/bin/env python3

"""
analizza_audio_spettrogramma.py crea due immagini:
        - floor.png: utilizza i log del server (server.log) e gli eventi salvati in eventsc.sv. Indica chi ha il il turno di parola e quando.
        - spettrogrammi.png: generato a partire dai file rx_200N.wav registrati da Linphonec. Indica cosa sente ogni UE.

Utilizzo:  python3 analizza_audio_spettrogramma.py risultati/<cartella>

Tutti i tempi sono convertiti in secondi dall'inizio dello scenario
"""

import argparse
import csv
import json
import os
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import spectrogram
import matplotlib
matplotlib.use("Agg")  # Le immagini vengono salvate su file senza aprire finestre a schermo
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

COLORI = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]
COLORE_PRIO = {"STANDARD": "black", "IMMINENT_PERIL": "darkorange", "EMERGENCY": "red"}
OPERATORS = Path(os.environ.get("OPERATORS", Path(__file__).resolve().parent.parent / "ptt_service" / "ptt_server" / "operators.conf"))


# Lettura dei dati per costruire le immagini

def leggi_ruoli(path): 
    ruoli = {}
    if os.path.exists(path):
        with open(path) as f:
            for riga in f:
                if ":" in riga and not riga.strip().startswith("#"):
                    nome, ruolo = riga.split(":")[:2]
                    ruoli[nome.strip()] = ruolo.strip().upper()
    return ruoli


def leggi_eventi(path, t_ini):
    """
    events.csv -> (eventi, marche)
    Esempio di righe:
        1791489365.2034886,mark,mark,1) 2003 parla (floor libero)
        1791489365.2035828,2003,request,STANDARD
    """

    eventi, marche = [], []
    with open(path) as f:
        for r in csv.DictReader(f):
            t = float(r["epoch"]) - t_ini  # Calcolo il tempo relativo in secondi
            if r["action"] == "mark":
                marche.append((t, r["prio"])) # Per le marche la colonna prio contiene il testo
            else:
                eventi.append((t, r["user"], r["action"], r["prio"]))
    return eventi, marche


def leggi_server_log(path, t_ini, t_fin):
    """
    Riga del log: 'timestamp_ns|componente|punto|id_richiesta|extra'
    turni  = [(utente, t_apertura, t_chiusura, motivo)]; il motivo puo' essere release, revocato o fine_test
    negati = [(utente, t)]  sono le richieste rifiutate dal server
    """
    righe = []
    with open(path, errors="replace") as f:
        for riga in f:
            p = riga.rstrip("\n").split("|", 4)
            if len(p) == 5 and p[0].isdigit():
                ts = int(p[0]) / 1e9 # Converte il timestamp da nanosecondi a secondi
                if t_ini - 3 <= ts <= t_fin + 5:  # Filtra le righe dello scenario
                    righe.append((ts - t_ini, p[2], p[3].split("-")[0], p[4]))
    righe.sort()

    aperti, turni, negati = {}, [], []  # Dizionario dei microfoni aperti (uno solo), lista turni  e lista rifiuti
    for t, punto, utente, extra in righe:
        if punto == "T5_unmute_fatto" or (punto == "T6_risposta" and extra.startswith(("esito=GRANTED", "esito=PRIORITY_UPDATE", "esito=PREEMPTED_GRANT"))):
            aperti.setdefault(utente, t)  
        elif punto == "T4b_mute_precedente":  
            for altro in [u for u in aperti if u != utente]:
                turni.append((altro, aperti.pop(altro), t, "revocato"))
        elif punto == "T5_mute_fatto" and utente in aperti:
            turni.append((utente, aperti.pop(utente), t, "release"))
        elif punto == "T6_risposta" and extra.startswith("esito=DENIED"):
            negati.append((utente, t))
    for utente, t0 in aperti.items(): 
        turni.append((utente, t0, t_fin - t_ini, "fine_test"))
    return sorted(turni, key=lambda x: x[1]), negati # Restituisce i turni ordinati per istante di apertura e la lista delle richieste negate


# Immagine floor.png

def disegna_floor(path, meta, turni, negati, eventi, marche, ruoli, colore, tmax):
    """
        Genera e salva il grafico che rappresenta l'assegnazione dei turni di parola.
        Rappresenta:
            - Barre colorate per gli intervalli in cui ciascun utente ha il diritto di parlare
            - Simboli che rappresentano request (triangoli), release (quadrati), richieste rifiutate (X rosse), turni interrotti (stelle)
            - Linee verticali con le etichette che descrivono lo scenario
    """
    utenti = meta["users"]
    n = len(utenti)
    ypos = {u: n - 1 - i for i, u in enumerate(utenti)}  # un utente per riga, il primo in alto
    fig, ax = plt.subplots(figsize=(13, 0.9 * n + 3.2))

    for u, t0, t1, motivo in turni:
        ax.barh(ypos[u], t1 - t0, left=t0, height=0.55, color=colore[u], alpha=0.85, zorder=2) # Barra colorata
        if motivo == "revocato":
            ax.plot(t1, ypos[u], "*", color="magenta", ms=13, mec="k", mew=0.5, zorder=5) # Stella per il REVOKE
   
    for t, u, azione, prio in eventi:
        if azione == "request": # Triangolo
            ax.plot(t, ypos[u] + 0.42, "v", color=COLORE_PRIO.get(prio, "black"), ms=7, zorder=4)
        else: # Release ==> Quadratino
            ax.plot(t, ypos[u] + 0.42, "s", color="gray", ms=5, zorder=4)

    for u, t in negati: # X rosse per il DENIED
        ax.plot(t, ypos[u], "x", color="red", ms=10, mew=2.5, zorder=5)

    for t, testo in marche: # Righe verticali
        ax.axvline(t, color="gray", ls=":", lw=0.8)
        ax.annotate(testo, (t, n - 0.1), xytext=(0, 4), textcoords="offset points", rotation=90, fontsize=8, va="bottom", ha="center", annotation_clip=False)

    ax.set_yticks([ypos[u] for u in utenti])
    ax.set_yticklabels([f"{u} ({ruoli[u]})" if u in ruoli else u for u in utenti])
    ax.set_ylim(-0.6, n - 0.1)
    ax.set_xlim(-2, tmax)
    ax.set_xlabel("Secondi dall'inizio dello scenario")
    pad = 10 + 4.6 * max((len(t) for _, t in marche), default=0)  # spazio per le etichette verticali
    ax.set_title(f"Scenario: {meta['scenario']} - barra = microfono aperto (dal server)", fontsize=11, pad=pad)
    legenda = [Line2D([0], [0], marker="v", color="w", mfc="black", ms=8, label="request STANDARD"),
               Line2D([0], [0], marker="v", color="w", mfc="darkorange", ms=8, label="IMMINENT_PERIL"),
               Line2D([0], [0], marker="v", color="w", mfc="red", ms=8, label="EMERGENCY"),
               Line2D([0], [0], marker="s", color="w", mfc="gray", ms=6, label="release"),
               Line2D([0], [0], marker="x", color="red", ls="", ms=9, mew=2, label="DENIED"),
               Line2D([0], [0], marker="*", color="magenta", mec="k", ls="", ms=11, label="REVOKED")]
    ax.legend(handles=legenda, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=6, fontsize=8)
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


# Immagine spettrogrammi.png

def disegna_spettrogrammi(path, meta, turni, colore, tmax, fmax):
    """
    Un pannello per UE: x = tempo, y = frequenza, colore = intensita'
    Converte i file ricevuti in spettrogrammi
    Allineato all'asse temporale di floor.png
    """
    utenti, toni, t_ini = meta["users"], meta["tones"], meta["t_run_start"]
    fig, assi = plt.subplots(len(utenti), 1, figsize=(13, 2.4 * len(utenti) + 1), sharex=True)
    assi = np.atleast_1d(assi)

    for ax, u in zip(assi, utenti):
        info = meta["rx"][u]
        fs, x = wavfile.read(os.path.join(os.path.dirname(path), info["file"]))
        if x.ndim > 1:  # Se la traccia e' stereo allora tengo solo il primo canale trasformando l'audio in mono
            x = x[:, 0]
        if x.dtype.kind in "iu":  # Verifico che i campioni siano numeri interi
            x = x / float(np.iinfo(x.dtype).max) # iinfo restituisce valore minimo e massimo e io recupero il massimo. In questo modo normalizzo nell'intervallo [-1.0, 1.0]

        # Finestre da 32 ms, una ogni 8 ms. Ogni finestra e' una colonna dello spettrogramma su cui viene calcolata la STFT
        n = int(0.032 * fs)
        freq, t, S = spectrogram(x, fs, window="hann", nperseg=n, noverlap=n - int(0.008 * fs), scaling="spectrum", mode="psd")
      
        """
            mtime: istante in cui la registrazione e' terminata
            len(x) / fs: durata del file audio (in secondi)
            mtime - len(x)/fs: inizio registrazione
            t_ini: istante di inizio dello scenario
            t: sono i tempi di ogni finestr dello spettrogramma
        """
        tempi = t + (info["mtime"] - len(x) / fs) - t_ini # Traslo i tempi in modo che lo zero corrisponda al momento in cui e' partito lo scenario

        ok = freq <= fmax  # Taglia l'asse y
        db = 10 * np.log10(S[ok] + 1e-12)  # Converte la potenza in decibel (scala logaritmica), mentre +1e-12 evita log10(0) = -infinito durante i silenzi
        ax.pcolormesh(tempi, freq[ok], db, shading="auto", cmap="magma", vmin=db.max() - 70, vmax=db.max()) # Disegan la griglia tempo-frequenza

        for id_utente, hz in toni.items(): 
            ax.axhline(hz, color=colore[id_utente], ls=":", lw=0.9) # Linea tratteggiata corrispondente alla frequenza attesa di ciascun utente
            ax.text(tmax, hz, f" {id_utente}", fontsize=7, color=colore[id_utente], va="center") # ID utente sul bordo destro
        for _, t0, t1, _ in turni: # Linee verticali in corrispondenza dell'apertura e chiusura del microfono
            ax.axvline(t0, color="w", ls=":", lw=0.5)
            ax.axvline(t1, color="w", ls=":", lw=0.5)
        ax.set_ylabel("Hz")
        ax.set_title(f"Audio ricevuto da {u}", fontsize=10)

    assi[-1].set_xlim(-2, tmax)
    assi[-1].set_xlabel("Secondi dall'inizio dello scenario")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def crea_grafici(cartella, fmax=2200):
    cartella = str(cartella)
    with open(os.path.join(cartella, "meta.json")) as f:
        meta = json.load(f)
    t_ini, t_fin = meta["t_run_start"], meta["t_run_end"]
    colore = {u: COLORI[i % len(COLORI)] for i, u in enumerate(meta["users"])}
    tmax = t_fin - t_ini + 2 # Durata dello scenario + 2 secondi di margine

    eventi, marche = leggi_eventi(os.path.join(cartella, "events.csv"), t_ini)
    turni, negati = leggi_server_log(os.path.join(cartella, "server.log"), t_ini, t_fin)

    png = os.path.join(cartella, "floor.png")
    disegna_floor(png, meta, turni, negati, eventi, marche, leggi_ruoli(OPERATORS), colore, tmax)
    png = os.path.join(cartella, "spettrogrammi.png")
    disegna_spettrogrammi(png, meta, turni, colore, tmax, fmax)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cartella")
    a = ap.parse_args()
    crea_grafici(a.cartella)