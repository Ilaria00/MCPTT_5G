FROM ueransim-gnb

USER root

RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        netcat-openbsd linphone-cli linphone-common sox libsox-fmt-all \
        python3 && \
    rm -rf /var/lib/apt/lists/* && \
    mkdir -p /root/.local/share/linphone
