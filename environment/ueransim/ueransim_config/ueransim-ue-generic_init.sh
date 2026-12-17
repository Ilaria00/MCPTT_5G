#!/bin/bash
# Script di init generico per i UE UERANSIM.
# UE_ID (1, 2, 3, ...) seleziona le variabili UE<N>_* del .env.

: "${UE_ID:?UE_ID non impostato}"

CFG=/UERANSIM/config/ue${UE_ID}.yaml
cp /mnt/ueransim/ueransim-ue-template.yaml "$CFG"

# Legge la variabile UE<N>_<NOME> dall'ambiente (es. UE3_KI)
get() {
    local v="UE${UE_ID}_$1"
    if [ -z "${!v}" ]; then
        echo "ERRORE: variabile $v non definita nel .env" >&2
        exit 1
    fi
    echo "${!v}"
}

# UE_IMEISV prima di UE_IMEI: UE_IMEI e' un prefisso di UE_IMEISV
sed -i \
    -e "s|MCC|${MCC}|g" \
    -e "s|MNC|${MNC}|g" \
    -e "s|UE_KI|$(get KI)|g" \
    -e "s|UE_OP|$(get OP)|g" \
    -e "s|UE_AMF|$(get AMF)|g" \
    -e "s|UE_IMEISV|$(get IMEISV)|g" \
    -e "s|UE_IMEI|$(get IMEI)|g" \
    -e "s|UE_IMSI|$(get IMSI)|g" \
    -e "s|NR_GNB_IP|${NR_GNB_IP}|g" \
    "$CFG"

./nr-ue -c "$CFG" &
exec bash "$@"
