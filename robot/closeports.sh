#!/bin/sh
# Auf dem Roboter: /data/autostart/closeports.sh start | stop
# Beendet den Webserver des Herstellers (goahead, Port 8888). /etc/rc.d/goahead.sh startet ihn
# bei jedem Boot im nur lesbaren System, kurz vor /data/autostart; deshalb hier bis zu 60 s warten.
case "$1" in
    start)
        (n=0
        while [ $n -lt 30 ]; do
            killall goahead 2>/dev/null && break
            sleep 2
            n=$((n + 1))
        done) < /dev/null > /dev/null 2>&1 &
        ;;
    stop) /etc/rc.d/goahead.sh start < /dev/null > /dev/null 2>&1 ;;
    *) echo "$0 start|stop"; exit 1 ;;
esac
