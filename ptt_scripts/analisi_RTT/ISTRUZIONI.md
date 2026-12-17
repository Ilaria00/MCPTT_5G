# Istruzioni per l'analisi dell'RTT negli scenari MCPTT

## 1. Avvio dei client UE
Dalla directory principale MCPTT_5G e, in quattro terminali separati (uno per ciascun utente), connettersi alla conferenza eseguendo:

```bash
./ptt_scripts/access_scenarios/join_conference.sh 2001
./ptt_scripts/access_scenarios/join_conference.sh 2002
./ptt_scripts/access_scenarios/join_conference.sh 2003
./ptt_scripts/access_scenarios/join_conference.sh 2004
```

## 2. Generazione del traffico di prova
In un nuovo terminale, accedere alla cartella ptt_scripts/analisi_RTT e avviare lo scenario desiderato:

```bash
python3 ptt_carico.py <normal|random|stress> [cicli]
```

## 3. Analisi dei log e generazione dei grafici
Una volta conclusa la generazione del traffico, avviare lo script di analisi passando la cartella della prova appena creata:

```bash
python3 ptt_analizza.py results/<cartella_test>
```
  