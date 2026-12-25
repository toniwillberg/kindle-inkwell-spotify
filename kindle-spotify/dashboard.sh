#!/bin/sh
# Starts the music server if needed, then opens Inkwell's Dashboard.
export HOME=/root
ready() { curl -s -o /dev/null --max-time 2 http://127.0.0.1:8765/; }
if ! ready; then
    setsid python3 /root/spotify/dashboard_server.py </dev/null >>/tmp/spotify.log 2>&1 &
    for i in 1 2 3 4 5 6 7 8 9 10; do ready && break; sleep 1; done
fi
# Opens at once with what it knew last, and fills in the present song.
dashboard-fetch >/dev/null 2>&1 &
exec dashboard
