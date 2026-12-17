# Istruzioni per l'esecuzione degli scenari MCPTT

## 1. Avvio dei client UE
Dalla directory principale 'MCPTT_5G' e in quattro terminali separati (uno per ciascun utente), avviare la connessione alla conferenza eseguendo:

```bash
./ptt_scripts/access_scenarios/join_conference.sh 2001
./ptt_scripts/access_scenarios/join_conference.sh 2002
./ptt_scripts/access_scenarios/join_conference.sh 2003
./ptt_scripts/access_scenarios/join_conference.sh 2004
```
Seguire le istruzioni a video in ciascun terminale per avviare 'linphonec' e la registrazione audio. 

## 2. Esecuzione dello scenario
In un nuovo terminale, dalla cartella contenente gli script, avviare lo scenario desiderato:

```bash
python3 run_scenario_spettrogramma.py scenari/06_complesso.scn
```
Quando compare "Premi Invio per avviare lo scenario", premere 'Invio' e aspettare che finisca.

## 3. Chiusura registrazioni e generazione grafici
Quando lo script segnala che lo scenario e' concluso:
1. In ciascuno dei 4 terminali Linphone, digitare in sequenza:
   ```text
   terminate
   quit
   ```
2. Aspettare qualche secondo che i file '.wav' si chiudano, quindi tornare al terminale dello script Python e premere 'Invio'.

## 4. Rigenerazione dei soli grafici (opzionale)
Per ricreare le immagini floor.png e spettrogrammi.png a partire da una cartella gia' esistente senza rieseguire lo scenario:

```bash
python3 analizza_audio_spettrogramma.py risultati/<nome_cartella>
```