#!/bin/sh
# Opens the full-screen Spotify app.
export HOME=/root
LOG=/tmp/spotify.log
# An Inkwell update brings a fresh system, without these packages.
if ! ls /usr/lib/python3*/site-packages/PIL >/dev/null 2>&1; then
    wait-online 30 && apk add --update-cache py3-pillow font-noto-thai >$LOG 2>&1
fi
# Lets the speakers' answers through the Kindle's firewall (mDNS replies only).
# Removed first, so opening the app again never adds it twice.
RULE="INPUT -i wlan0 -p udp --sport 5353 -j ACCEPT"
kindle iptables -D $RULE >/dev/null 2>&1
kindle iptables -I $RULE >/dev/null 2>&1
exec python3 /root/spotify/player.py >>$LOG 2>&1
