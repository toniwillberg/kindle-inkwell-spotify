# Kindle Spotify remote for Inkwell

By Toni Willberg.

A full-screen Spotify remote for a jailbroken Kindle Paperwhite 4 running
[Inkwell](https://github.com/pragyaangaur/inkwell), plus a small music remote on
Inkwell's Dashboard. Plain Python and shell, with nothing to compile.

![The player](docs/player.png)

## Dependencies

- A jailbroken Kindle Paperwhite 4. It has been used on firmware 5.17.1.0.3.
- [Inkwell](https://github.com/pragyaangaur/inkwell) installed on the Kindle
  (used on 1.9.0-beta.5). The app and the Dashboard integration rely on it.
- Wi-Fi on the Kindle for the first install, to download Pillow and a Thai font.
- `ssh` and `scp` on your computer, to deploy.
- A Spotify Premium account and a Spotify developer app for the one-time login.

## Install or update

Turn on SSH in Inkwell's SSH app, close any open app on the Kindle, then:

    ./deploy.sh KINDLE_IP

It copies `kindle-spotify/` to the Kindle, runs `install.sh` there, and asks for
the Kindle's SSH password twice. The first install downloads Pillow and a Thai
font, so the Kindle needs Wi-Fi.

## Log in to Spotify (once)

Needs Spotify Premium.

1. Create an app at https://developer.spotify.com/dashboard with the redirect
   URI `http://127.0.0.1:8888/callback`, and copy its Client ID.
2. Connect with a tunnel, so the browser on your computer can reach the Kindle:

       ssh -p 2022 -L 8888:127.0.0.1:8888 root@KINDLE_IP

3. On the Kindle, run this and open the address it prints:

       python3 /root/spotify/spotify_remote.py login YOUR_CLIENT_ID

## Files

| File | What it does |
|---|---|
| `deploy.sh` | Copies the app to the Kindle and runs `install.sh` |
| `kindle-spotify/player.py` | The full-screen app: layout, touch and partial e-ink updates |
| `kindle-spotify/dashboard_server.py` | The music section on Inkwell's Dashboard |
| `kindle-spotify/spotify_remote.py` | Spotify login and commands, also usable from a shell |
| `kindle-spotify/quick.py` | Keeps the connection to Spotify open, for speed |
| `kindle-spotify/cast.py` | Finds Google speakers and asks what they play |
| `kindle-spotify/launcher.sh`, `dashboard.sh` | Start the app and the Dashboard |
| `kindle-spotify/install.sh` | Installs everything on the Kindle |
| `preview.py` | Draws the player on your computer |
| `tests/` | Tests against a simulated Kindle, Spotify and speakers |
| `tests/fonts/` | Inter and Cormorant for the preview and tests (OFL 1.1) |

## Change the layout

The screen is a list of parts in `player.py` (`PARTS`). Each names the values it
shows and is redrawn only when one of them changes. After a change, look at it
with:

    python3 -m pip install pillow
    python3 preview.py

## Tests

They need Python 3, Pillow and openssl, and run on Linux and macOS:

    python3 -m pip install pillow
    sh tests/run.sh

## When something is wrong

    tail -20 /tmp/spotify.log                  the app's log, on the Kindle
    python3 /root/spotify/cast.py              which speakers it finds
    python3 /root/spotify/spotify_remote.py devices    what Spotify sees

"Partial updates off" in the log means the app fell back to slow full-screen
redraws, and says why.

## Remove it

On the Kindle:

    sed -i '/^Spotify|/d; s#/usr/local/bin/spotify-dashboard#/usr/local/bin/dashboard#' /etc/own/apps
    sed -i '/^server = http:\/\/127.0.0.1:8765/d; /^token = /d' /mnt/us/linux/dashboard.conf
    rm -r /root/spotify /root/kindle-spotify /root/.config/spotify-remote
    rm /usr/local/bin/spotify /usr/local/bin/spotify-dashboard
    killall home

## Fonts

`tests/fonts` has Inter and Cormorant for the preview and the tests, both under
the SIL Open Font License 1.1 (see `tests/fonts/OFL.txt`). The Kindle uses
Inkwell's own copies.

## License

MIT. See [LICENSE](LICENSE).
