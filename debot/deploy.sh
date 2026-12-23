#!/bin/sh
# Auf dem Mac: ./deploy.sh [try|on|off|status]   kopiert debot auf den Roboter und schaltet um
set -e
cd "$(dirname "$0")"
HOST=${DEBOT_HOST:-deebot}
case "${1:-}" in
    ""|try|on|off|status) ;;
    *) echo "deploy.sh [try|on|off|status]"; exit 1 ;;
esac
if [ "${1:-}" != off ] && [ "${1:-}" != status ]; then
    COPYFILE_DISABLE=1 tar --uid 0 --gid 0 -cf - ros.py robot.py schedule.py mds.py video.py manual.py quiet.py server.py index.html run.sh -C ../wasd camera.py |
        ssh "$HOST" 'mkdir -p /data/debot && cd /data/debot && tar xf - && chmod 755 run.sh && sync'
    echo "kopiert"
fi
[ -z "${1:-}" ] || ssh "$HOST" "/data/debot/run.sh $1; sleep 4; /data/debot/run.sh status"
