#!/bin/sh
# Adds a Spotify app to Inkwell. Run it on the Kindle. Safe to run again.
# P is only for testing: a folder to install into instead of the Kindle.
set -e
P=${P:-}
cd "$(dirname "$0")"
APPS=$P/etc/own/apps
CONF=$P/mnt/us/linux/dashboard.conf
DEST=$P/root/spotify
BIN=$P/usr/local/bin/spotify
[ -f "$APPS" ] || { echo "This isn't Inkwell. Run it on the Kindle, over SSH."; exit 1; }
if [ -z "$P" ]; then
    echo "Installing the drawing library (needs Wi-Fi)..."
    apk add --update-cache py3-pillow || {
        echo "That failed, so nothing was changed. Check Wi-Fi and try again."; exit 1; }
    apk add font-noto-thai || echo "No Thai font. Thai titles won't show properly."
fi
mkdir -p "$DEST"
cp spotify_remote.py quick.py cast.py player.py dashboard_server.py "$DEST/"
cp launcher.sh "$BIN"
cp dashboard.sh "$BIN-dashboard"
chmod 755 "$BIN" "$BIN-dashboard"
rm -f "$DEST/spotify_server.py" "$DEST/buttons.txt"

# The music on the Dashboard, unless it already shows a server of your own.
touch "$CONF"
if grep -E '^[[:space:]]*server[[:space:]]*=' "$CONF" | grep -qv 'http://127\.0\.0\.1:8765'; then
    echo "Your Dashboard uses another server, so the music isn't added to it."
else
    [ -s "$DEST/token" ] || (umask 077
        python3 -c 'import secrets; print(secrets.token_urlsafe(24))' > "$DEST/token")
    [ -z "$(tail -c 1 "$CONF")" ] || echo >> "$CONF"
    grep -Ev '^[[:space:]]*(server|token|refresh_minutes)[[:space:]]*=' "$CONF" > "$CONF.new" || true
    printf 'refresh_minutes = 1\nserver = http://127.0.0.1:8765\ntoken = %s\n' "$(cat "$DEST/token")" >> "$CONF.new"
    mv "$CONF.new" "$CONF"
    sed 's#|/usr/local/bin/dashboard$#|/usr/local/bin/spotify-dashboard#' "$APPS" > "$APPS.new"
    mv "$APPS.new" "$APPS"
fi
# Servers from before an update would keep running the old version.
[ -n "$P" ] || pkill -f '/root/spotify/(spotify|dashboard)_server.py' || true
if ! grep -q '^Spotify|' "$APPS"; then
    [ -z "$(tail -c 1 "$APPS")" ] || echo >> "$APPS"
    echo 'Spotify|drop|/usr/local/bin/spotify' >> "$APPS"
fi
sync
if [ -f "$P/root/.config/spotify-remote/login.json" ]; then
    echo "Installed. You are still logged in."
else
    echo "Installed. Now log in:"
    echo "  python3 /root/spotify/spotify_remote.py login YOUR_CLIENT_ID"
fi
