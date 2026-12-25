"""A faster way to Spotify. Setting up a secure connection is slow on the
Kindle, so each thread keeps its own open and uses it again.

By Toni Willberg.
"""
import http.client
import io
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse

import spotify_remote as spotify

local = threading.local()
TLS = ssl.create_default_context()


def send(request):
    """Does what spotify_remote.send does, on a connection kept open."""
    url = urllib.parse.urlsplit(request.full_url)
    kept = local.__dict__.setdefault("kept", {})
    path = url.path + ("?" + url.query if url.query else "")
    headers = dict(request.header_items())
    if request.data is not None:
        headers.setdefault("Content-type", "application/x-www-form-urlencoded")
    for attempt in (1, 2):
        conn, used = kept.pop(url.netloc, (None, 0))
        if conn and time.time() - used > 45:
            conn.close()
            conn = None
        reused = conn is not None
        if not conn:
            conn = (http.client.HTTPSConnection(url.netloc, timeout=10,
                                                context=TLS)
                    if url.scheme == "https" else
                    http.client.HTTPConnection(url.netloc, timeout=10))
        try:
            conn.request(request.get_method(), path, request.data, headers)
            answer = conn.getresponse()
            body = answer.read()
            break
        except (ConnectionError, http.client.HTTPException, OSError) as e:
            conn.close()
            # The other end had closed the kept connection: take a new one.
            if reused and isinstance(e, (ConnectionError,
                                         http.client.RemoteDisconnected)):
                continue
            raise spotify.RemoteError(f"Can't reach Spotify: {e}")
    if not answer.will_close:
        kept[url.netloc] = (conn, time.time())
    if answer.status >= 400:
        raise urllib.error.HTTPError(request.full_url, answer.status,
                                     answer.reason, answer.headers,
                                     io.BytesIO(body))
    try:
        return json.loads(body) if body else None
    except ValueError:
        return None
