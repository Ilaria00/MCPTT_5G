#!/usr/bin/env python3

"""
ptt_analizza.py - Funzionamento:
    - Analizza una prova generata da ptt_carico.py
    - Unisce le tracce di client e server per request_id e calcola la durata di ogni fase di ogni richiesta
    - Produce i grafici:
        tipi_boxplot.png e tipi_fasi.png per lo scenario normal
        fasi_boxplot.png e fasi_media.png per gli scenari random e stress

Uso: python3 ptt_analizza.py results/<cartella_prova>

"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd 

YLIM_FASI_MEDIA = (0, 4) # scala lineare per i grafici delle medie
YLIM_FASI_BOX = (0.01, 100) # Scala logaritmica per i boxplot perche' ci sono molti outlier

# Checkpoint in ordine cronologico: nome della fase che termina in quel punto
FASI = {
    "T1k_kernel": "andata (rete)", 
    "T1_ricezione": "attesa lettura (server)",
    "T2_verificato": "verifica operatore",
    "T3_inizio": "attesa lock",
    "T4_lista_letta": "json_list",
    "T4b_mute_precedente": "mute precedente",
    "T5_unmute_fatto": "mute/unmute",
    "T5_mute_fatto": "mute/unmute",
    "T5b_ssrc_letto": "uuid_getvar (SSRC)",
    "T6_risposta": "log + risposta",
    "T7_ricezione": "ritorno",
}

ORDINE_FASI = ["andata", "andata (rete)", "attesa lettura (server)", "verifica operatore", "attesa lock", "json_list", "mute precedente",
               "mute/unmute", "uuid_getvar (SSRC)", "log + risposta", "ritorno"]

GRUPPI = {
    "andata (rete)": "Rete uplink (client -> server)",
    "attesa lettura (server)": "Attesa di lettura nel server (socket, GIL)",
    "verifica operatore": "Avvio thread, decodifica e autorizzazione",
    "attesa lock": "Attesa del lock globale",
    "json_list": "Lettura lista conferenza (ESL)",
    "mute precedente": "Modifica audio (ESL mute/unmute)",
    "mute/unmute": "Modifica audio (ESL mute/unmute)",
    "uuid_getvar (SSRC)": "Lettura SSRC (ESL)",
    "log + risposta": "Log, costruzione e invio risposta",
    "ritorno": "Rete downlink (server -> client)",
}
COLORI = {
    "Rete uplink (client -> server)": "#3498db",
    "Attesa di lettura nel server (socket, GIL)": "#95a5a6",
    "Avvio thread, decodifica e autorizzazione": "#f39c12",
    "Attesa del lock globale": "#f1c40f",
    "Lettura lista conferenza (ESL)": "#e67e22",
    "Modifica audio (ESL mute/unmute)": "#e74c3c",
    "Lettura SSRC (ESL)": "#c0392b",
    "Log, costruzione e invio risposta": "#9b59b6",
    "Rete downlink (server -> client)": "#2ecc71",
}

# Categorie di risposta
NOMI = {"DENIED_BUSY": "Denied", "PRIORITY_UPDATE": "Aggiornamento priorita'",
        "GRANTED": "Granted (canale libero)", "PREEMPTED_GRANT": "Granted con preemption"}

ACK_MIC, ACK_NOMIC = "Ack (release con microfono)", "Ack (release senza microfono)"

TIPI = ["Denied", ACK_NOMIC, "Aggiornamento priorita'", ACK_MIC, "Granted (canale libero)", "Granted con preemption"]


def classifica_risposta(esito, checkpoint): # Restituisce una descrizione dell'esito di una richiesta
    if esito == "ACK":
        return ACK_MIC if "T5_mute_fatto" in checkpoint else ACK_NOMIC
    return NOMI.get(esito, esito)


def carica(test_dir):
    """
        Legge i log, scarta il warm-up (T0 < start_ns) e raggruppa i checkpoint per request_id.
        Conta anche le risposte arrivate al client senza richiesta in sospeso.

        I valori ritornati sono:
            - eventi --> request_id: {checkpoint: timestamp_ns}}. Serve a calcolare la durata (in ms) di ogni fase tramite sottrazione tra timestamp
            - esito --> {request_id: esito scritto dal server in T6}. Serve ad indicare il tipo di richiesta nei grafici
            - senza_pending e' il numero di risposte arrivate a un client senza richiesta in sospeso
    """
    start = int((test_dir / "start_ns.txt").read_text())
    eventi, esito, senza_pending = {}, {}, 0
    for f in list(test_dir.glob("client_*.log")) + [test_dir / "server.log"]: # Ciclo su tutti i file di log (client e server)
        for line in f.read_text().splitlines():
            p = line.split("|", 4)
            if len(p) < 5:
                continue
            ts, cp, rid, extra = int(p[0]), p[2], p[3], p[4] # Estrae: timestamp, checkpoint, request_id, info extra
            if rid == "-":
                # Se manca il request id, si tratta di una risposta ricevuta dopo l'inizio del test 
                # e non e' un REVOKED allora si tratta di un'anomalia
                if cp == "T7_notifica" and ts >= start and not extra.startswith("esito=REVOKED"):
                    senza_pending += 1
                continue
            if int(rid.split("-")[1]) < start: # Scarto il warm-up
                continue
            if rid not in eventi:
                eventi[rid] = {}
            eventi[rid][cp] = ts
            if cp == "T6_risposta":
                esito[rid] = extra.split(";")[0].replace("esito=", "") # Ad esempio da extra estrae "esito=GRANTED" e tiene solo "GRANTED"
    return eventi, esito, senza_pending


def calcola(eventi, esito):
    """
        Per ogni richiesta completa calcola la durata di ogni fase e l'RTT totale
    """
    fasi, tot, scartate = [], [], 0 # Durate per fase, durate totali, richieste scartate
    obbligatori = {"T0_invio", "T1k_kernel", "T1_ricezione", "T6_risposta", "T7_ricezione"} # checkpoint che ogni richiesta dovrebbe avere
    
    for rid, e in eventi.items():
        if obbligatori - e.keys():                           
            scartate += 1  
            continue 

        descrizione_risposta = classifica_risposta(esito[rid], e)
        ts_precedente = e["T0_invio"]
        fasi_richiesta = []
        for cp, fase in FASI.items():
            if cp in e:
                fasi_richiesta.append((rid, descrizione_risposta, fase, (e[cp] - ts_precedente) / 1e6)) # Nell'ultimo campo inserisco la durata di quella fase per quella richiesta
                ts_precedente = e[cp]
        if any(r[3] < 0 for r in fasi_richiesta):
            scartate += 1
            continue
        fasi += fasi_richiesta
        tot.append((rid, descrizione_risposta, descrizione_risposta, (e["T7_ricezione"] - e["T0_invio"]) / 1e6)) # L'ultimo campo e' l'RTT
    cols = ["rid", "tipo", "chiave", "ms"] # Nomi delle 4 colonne per i DataFrame
    return pd.DataFrame(fasi, columns=cols), pd.DataFrame(tot, columns=cols), scartate # Restituisce i due DataFrame (fasi, tot) e il numero totale di richieste scartate


def statistiche(df, ordine):
    """
        Raggruppa le righe per chiave, ovvero la fase o il tipo di risposta, seleziona la colonna dei tempi,
        per ogni gruppo calcola il numero di campioni (n), media, mediana, 95° percentile e valore massimo
    """
    return (df.groupby("chiave").ms.agg(n="count", media="mean", mediana="median", p95=lambda s: s.quantile(0.95), max="max").reindex(ordine).round(3))


# Funzioni per lo scenario normal
def boxplot_tipi(df, ordine, titolo, file): # Crea il boxplot dei diversi tipi di risposta
    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.boxplot([df[df.chiave == o].ms for o in ordine], showmeans=True)
    ax.set_xticklabels(ordine, rotation=30, ha="right")
    ax.set_ylabel("RTT (ms)")
    ax.set_ylim(bottom=0)
    ax.set_title(titolo)
    fig.tight_layout()
    fig.savefig(file, dpi=150)
    plt.close(fig)

def grafico_fasi_per_tipo(fasi, titolo, file): # Genera un grafico che mostra l'RTT medio complessivo per ogni tipo di risposta e quanto tempo speso in ogni fase
    f = fasi.assign(gr=fasi.chiave.map(GRUPPI)) # Crea una copia di fasi con un elemento in piu' ovvero l'etichetta presente in GRUPPI
    # Calcola il tempo medio di ogni macro fase per ciascun tipo di risposta
    m = f.groupby(["rid", "tipo", "gr"]).ms.sum().groupby(level=["tipo", "gr"]).mean().unstack().fillna(0)
    m = m[[g for g in dict.fromkeys(GRUPPI.values()) if g in m]]
    m = m.loc[m.sum(axis=1).sort_values().index]
    n = f.groupby("tipo").rid.nunique()

    x = list(range(len(m)))
    base = pd.Series(0.0, index=m.index)
    fig, ax = plt.subplots(figsize=(12, 5.5))
    for g in m.columns:
        ax.bar(x, m[g].values, bottom=base.values, label=g, color=COLORI[g], edgecolor="black")
        base += m[g]
    for i, t in enumerate(m.index):
        ax.text(i, base[t] + 0.1, f"{base[t]:.1f} ms", ha="center", va="bottom", fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{t}\n(N={n[t]})" for t in m.index], rotation=30, ha="right")
    ax.set_ylabel("Tempo medio (ms)")
    ax.set_ylim(0, base.max() * 1.12)
    ax.set_title(titolo, fontweight="bold")
    h, l = ax.get_legend_handles_labels()        
    ax.legend(h[::-1], l[::-1], loc="center left", bbox_to_anchor=(1.01, 0.5), fontsize=8) # Legenda nello stesso ordine in cui sono impilate le fasi
    fig.tight_layout()
    fig.savefig(file, dpi=150, bbox_inches="tight")
    plt.close(fig)


# Funzione per lo scenario random e stress
def grafici_fasi(fasi, ordine, nome, cartella): # Crea boxplot e grafico delle medie
    n = fasi.groupby("chiave").size() # Conta quante misurazioni ci sono per ciascuna fase
    etichette = [f"{o}\n(n={n[o]})" for o in ordine] # Crea le etichette su due righe: nome fase + (n=...)
    pos = list(range(1, len(ordine) + 1))
    for tipo_grafico in ("media", "boxplot"):
        fig, ax = plt.subplots(figsize=(10, 5.5))
        if tipo_grafico == "media":
            m = fasi.groupby("chiave").ms.mean().reindex(ordine) # fasi = (rid, tipo, chiave, ms), raccolgo per chiave (quindi per ciascuna fase) e calcolo la media
            ax.bar(pos, m.values)
            for p, v in zip(pos, m.values):
                ax.text(p, v, f"{v:.2f}", ha="center", va="bottom", fontsize=8)   # Scrive il valore sopra la barra
            ax.set_ylim(*YLIM_FASI_MEDIA)
            ax.set_ylabel("Tempo medio (ms)")
            ax.set_title(f"Tempo medio per fase - {nome}")
        else:
            durate_per_fase = []
            for nome_fase in ordine:
                righe_della_fase = fasi[fasi.chiave == nome_fase]   
                durate = righe_della_fase.ms     
                durate_per_fase.append(durate)
            ax.boxplot(durate_per_fase, showmeans=True)   # triangolo = media
            ax.set_yscale("log")
            ax.set_ylim(*YLIM_FASI_BOX)
            ax.set_ylabel("Tempo (ms, scala log)")
            ax.set_title(f"Distribuzione per fase - {nome}")
        ax.set_xticks(pos)
        ax.set_xticklabels(etichette, rotation=30, ha="right")      
        fig.tight_layout()
        fig.savefig(cartella / f"fasi_{tipo_grafico}.png", dpi=150)
        plt.close(fig)


def main():
    test_dir = Path(sys.argv[1])
    modo = test_dir.name.split("_")[0]
    eventi, esito, senza_pending = carica(test_dir)
    fasi, tot, scartate = calcola(eventi, esito)

    # Controllo PENDING
    n_t0 = sum("T0_invio" in e for e in eventi.values())
    n_t7 = sum("T7_ricezione" in e for e in eventi.values())
    ok = senza_pending == 0 and n_t0 == n_t7
    print(f"Richieste complete: {len(tot)} | scartate: {scartate}")
    esito_controllo = "OK" if ok else "ATTENZIONE: possibile sovrapposizione"
    print(f"Controllo PENDING: inviate={n_t0}, ricevute={n_t7}, senza_pending={senza_pending} -> {esito_controllo}")

    # Statistiche per fase
    fasi_presenti = set(fasi.chiave) 
    fasi_in_ordine = []
    for f in ORDINE_FASI:
        if f in fasi_presenti:
            fasi_in_ordine.append(f)
    print("\n Fasi (ms): \n", statistiche(fasi, fasi_in_ordine))

    tipi = [t for t in TIPI if (tot.tipo == t).any()] # Raccoglie i tipi di risposta presenti nei log
   
    if modo != "normal":
        grafici_fasi(fasi, fasi_in_ordine, test_dir.name, test_dir)
        return

    # E' necessario avere la stessa quantita' di esempi da ogni tipo di risposta
    n = min((tot.tipo == t).sum() for t in tipi)
    tot_bilanciato = tot.groupby("tipo").sample(n=n, random_state=1)
    boxplot_tipi(tot_bilanciato, tipi, f"RTT per tipo di risposta (n={n}) - {test_dir.name}", test_dir / "tipi_boxplot.png")
    fasi_bilanciate = fasi[fasi.rid.isin(tot_bilanciato.rid)]
    grafico_fasi_per_tipo(fasi_bilanciate, f"RTT medio per tipo di richiesta, scomposto per fase - {test_dir.name}", test_dir / "tipi_fasi.png")

if __name__ == "__main__":
    main()