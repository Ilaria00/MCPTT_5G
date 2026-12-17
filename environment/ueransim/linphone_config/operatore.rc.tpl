[sip]
sip_port=5060
media_encryption=none
# 0 = il Contact usa l'IP locale (quello della route verso FreeSWITCH, cioe' uesimtun0)
# invece dell'hostname del container (sip:linphone@nr_ueN, URL non valido)
guess_hostname=0
in_call_timeout=0
keepalive_period=10000 # Dimostra che i messaggi UDP periodici sono legati a questo parametro

[proxy_0]
reg_proxy=sip:@SERVER_IP@
reg_identity=sip:@USER@@@SERVER_IP@
reg_sendregister=0
publish=0

[auth_info_0]
username=@USER@
userid=@USER@
passwd=@PASSWORD@
realm=@SERVER_IP@
domain=@SERVER_IP@
algorithm=MD5

[audio_codec_0]
mime=PCMU
rate=8000
channels=1
enabled=1

[audio_codec_1]
mime=PCMA
rate=8000
channels=1
enabled=1

[audio_codec_2]
mime=opus
rate=48000
channels=2
enabled=0

[audio_codec_3]
mime=speex
rate=16000
channels=1
enabled=0

[audio_codec_4]
mime=speex
rate=8000
channels=1
enabled=0