FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tcpdump \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/ptt
CMD ["python3", "-u", "/opt/ptt/ptt_service/ptt_server/ptt_server.py"]