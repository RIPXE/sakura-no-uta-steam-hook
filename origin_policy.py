"""Origin policy for the local Sakura no Uta text bridge.

Every endpoint (WS stream, health, textinput, shutdown) is usable by:

* native clients with no ``Origin`` header -- curl, PowerShell, Python
  websockets;
* a page served from ``http``/``https``/``ws``/``wss`` on loopback
  (``127.0.0.1``, ``localhost``, ``::1``), including a local Vite dev server;
* Tauri's local webview origin (``http(s)://tauri.localhost`` on Windows, or
  ``tauri://localhost`` on other platforms).

Opaque origins (``Origin: null``), empty values and ``file://`` origins are
rejected everywhere.  Chrome sends ``Origin: null`` for a local-file page, but
a sandboxed cross-site iframe also has an opaque origin; accepting it would
let any web page open the WebSocket and read the game text (or call
``/health``).  Serve a local frontend from loopback or a Tauri webview instead
of ``file://``.

State-changing endpoints (``textinput``, ``shutdown``) are POST-only as well,
so a cross-site page cannot trigger them with a simple GET (an image tag or a
link); the browser-supplied ``Origin`` on POST is checked by this policy.
"""

from urllib.parse import urlparse

ALLOWED_HOSTS = ("127.0.0.1", "localhost", "::1", "tauri.localhost")
LOCAL_SCHEMES = ("http", "https", "ws", "wss")


def origin_header_allowed(origin):
    """Return True when the raw ``Origin`` header value may use the bridge."""
    if origin is None:
        return True
    origin = origin.strip()
    if origin in ("", "null"):
        return False
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme == "file":
        return False
    if parsed.scheme == "tauri":
        return parsed.hostname in ("localhost", "tauri.localhost")
    return parsed.scheme in LOCAL_SCHEMES and parsed.hostname in ALLOWED_HOSTS


def origin_allowed(request):
    """Return True when a request's ``Origin`` may use the bridge.

    Read endpoints (WS, health) and write endpoints share this policy:
    ``Origin: null``, empty and ``file://`` origins are never accepted.
    """
    return origin_header_allowed(request.headers.get("Origin"))


def write_origin_allowed(request):
    """Write policy for POST endpoints (textinput/shutdown)."""
    return origin_header_allowed(request.headers.get("Origin"))
