# Istruzioni per l'analisi del timeout NAT negli scenari MCPTT

## 1. Avvio dei client UE
Dalla directory principale MCPTT_5G e, in due terminali separati (uno per ciascun utente coinvolto), connettersi alla conferenza eseguendo:

```bash
./ptt_scripts/access_scenarios/join_conference.sh 2002
./ptt_scripts/access_scenarios/join_conference.sh 2003
```

## 2. Esecuzione del test di inattivita' NAT
In un nuovo terminale, aprire la cartella ptt_scripts/analisi_NAT e avviare i test:


```bash
./ptt_nat_test.sh
```

```bash
NAT_WAIT=10 ./ptt_nat_test.sh
```

 