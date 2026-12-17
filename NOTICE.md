# Crediti e software di terzi

Questo testbed deriva in parte da:

- **docker_open5gs** di Supreeth Herle
  https://github.com/herlesupreeth/docker_open5gs
  Licenza: BSD 2-Clause, Copyright (c) 2020-2025, Supreeth Herle
  (testo in `licenses/docker_open5gs-LICENSE`).
  Da questo progetto provengono la struttura dei container Open5GS e UERANSIM,
  il file `.env` e il compose di base, modificati per gli scopi di questo lavoro.

- **freeswitch-docker** di Patrick Baus
  https://github.com/PatrickBaus/freeswitch-docker
  Licenza: GPL v3 (testo in `licenses/freeswitch-docker-LICENSE`).
  L'immagine `freeswitch-media-server` è costruita a partire dalla sua immagine
  (`ghcr.io/patrickbaus/freeswitch-docker`), estesa con tcpdump.

- **FreeSWITCH** (https://github.com/signalwire/freeswitch)
  I file in `environment/freeswitch/freeswitch_config/` derivano dalla
  configurazione predefinita contenuta nell'immagine, modificata per questo lavoro.
  Licenza: vedi il file LICENSE del progetto originale.

Software utilizzato nei container: Open5GS, UERANSIM, Linphone, MongoDB. Ciascuno resta soggetto alla propria licenza.
