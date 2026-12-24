#!/bin/sh
# Laeuft auf dem Roboter als /data/connectivity/run.sh: start | stop | try | on | off | status
# try: medusa bis zum naechsten Neustart ersetzen, nach 15 min von selbst zurueck
# on:  dauerhaft ersetzen          off: medusa wieder einsetzen
DIR=/data/connectivity
HOOK=/data/autostart/medusa.sh       # gibt es diese Datei, startet /etc/rc.d/medusa.sh nichts
PIDS=/tmp/connectivity.pid           # Schleife
KEEP=/tmp/connectivity.keep
LOG=/tmp/log/connectivity.log

pids() { ps -ef | grep "$1" | grep -v grep | awk '{print $2}'; }

start() {
    [ -f $PIDS ] && kill -0 `cat $PIDS` 2>/dev/null && return
    mkdir -p /tmp/log
    cd $DIR
    (while true; do
        [ -f $LOG ] && [ `wc -c < $LOG` -gt 500000 ] && mv $LOG $LOG.alt
        python $DIR/server.py --mds /tmp/mds_cmd.sock
        echo "`date` connectivity beendet, neuer Start"
        sleep 3
    done) < /dev/null >> $LOG 2>&1 &
    echo $! > $PIDS
}

stop() {
    [ -f $PIDS ] && kill `cat $PIDS` 2>/dev/null
    rm -f $PIDS
    P=`pids "$DIR/server.py"`
    [ -n "$P" ] && kill $P
}

# Erst die Neustart-Schleife beenden: sie wuerde sonst auch deebot abschiessen
medusa_down() {
    P=`pids "/etc/rc.d/medusa.sh start"`
    [ -n "$P" ] && kill -9 $P
    killall -9 medusa ecoSystem 2>/dev/null
    sleep 1
}

medusa_up() {
    [ -n "`pidof medusa`" ] && return
    rm -f /tmp/mds_cmd.sock
    /etc/rc.d/medusa.sh start < /dev/null > /dev/null 2>&1
}

case "$1" in
    start) start ;;
    stop) stop ;;
    try)
        # schon dauerhaft umgeschaltet: medusa darf nicht nach 15 min zurueckkommen
        if [ -f $HOOK ]; then medusa_down; start; exit; fi
        rm -f $KEEP
        medusa_down
        start
        (sleep 900; [ -f $KEEP ] || $DIR/run.sh off) < /dev/null > /dev/null 2>&1 &
        ;;
    on)
        touch $KEEP
        printf '#!/bin/sh\n# Ersetzt medusa durch connectivity. Loeschen stellt medusa wieder her.\nexec %s/run.sh "$1"\n' $DIR > $HOOK
        chmod 755 $HOOK
        sync
        medusa_down
        start
        ;;
    off)
        touch $KEEP
        rm -f $HOOK
        sync
        stop
        sleep 1
        medusa_up
        ;;
    status)
        echo "medusa: `pidof medusa || echo aus`   deebot: `pidof deebot || echo aus`"
        echo "connectivity:  `pids "$DIR/server.py" | tr '\n' ' '`"
        [ -f $HOOK ] && echo "nach Neustart: connectivity" || echo "nach Neustart: medusa"
        ;;
    *) echo "$0 start|stop|try|on|off|status"; exit 1 ;;
esac
