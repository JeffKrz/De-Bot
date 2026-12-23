#!/bin/sh
# Auf dem Roboter: /data/autostart/nointernet.sh start | stop | status
# Sperrt das Internet, das Heimnetz bleibt erreichbar. iptables gibt es auf dem Roboter nicht.
# IPv4: Sperr-Route mit Metrik 0 gewinnt gegen die Route von dhcpcd (302), auch nach einem neuen Lease.
# IPv6: aus, damit gibt es keine oeffentliche Adresse mehr.
V6=/proc/sys/net/ipv6/conf

ipv6_off() {     # default: gilt auch, wenn der WLAN-Treiber neu geladen wird
    for i in default wlan0 wlan1; do
        [ -f $V6/$i/disable_ipv6 ] && echo $1 > $V6/$i/disable_ipv6
    done
}

case "$1" in
    start)
        ip route | grep -q "^unreachable default" || ip route add unreachable default
        ipv6_off 1
        ;;
    stop)
        ip route del unreachable default
        ipv6_off 0
        ;;
    status)
        ip route
        ip addr show wlan0 | grep inet
        ;;
    *) echo "$0 start|stop|status"; exit 1 ;;
esac
