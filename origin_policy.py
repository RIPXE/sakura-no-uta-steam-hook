"""Origin policy for the local Sakura no Uta text bridge.

Read-only callers (WS stream, health) may come from:

* no ``Origin`` header -- curl, PowerShell, native clients;
* an opaque origin (``null``) or a ``file://`` page -- a frontend opened
  from a local file;
* an ``http``/``https``/``ws``/``wss`` origin on loopback
  (``127.0.0.1``, ``localhost``, ``::1``), including a local Vite dev server;
* Tauri's local webview origin (``http(s)://tauri.localhost`` on Windows, or
  ``tauri://localhost`` on other platforms).

State-changing POST endpoints (``textinput``, ``shutdown``) use a stricter
policy: an opaque/empty origin is rejected there, because a sandboxed
cross-site iframe can produce ``Origin: null`` with a form POST. Native
callers (no ``Origin``) and loopback/Tauri origins remain allowed. All
state-changing endpoints are POST-only, so a cross-site page cannot trigger
them with a simple GET (an image tag or a link), and the browser-supplied
``Origin`` on POST is checked by this policy.
"""

from urllib.parse import urlparse

ALLOWED_HOSTS = ("127.0.0.1", "localhost", "::1", "tauri.localhost")
LOCAL_SCHEMES = ("http", "https", "ws", "wss")


def origin_header_allowed(origin, allow_opaque=True):
    """Return True when the raw ``Origin`` header value may use the bridge.

    ``allow_opaque`` controls whether an opaque origin (``null``), an empty
    value, or a ``file://`` origin is accepted. WS/health allow it for local
    file frontends; write endpoints do not.
    """
    if origin is None:
        return True
    origin = origin.strip()
    if origin in ("", "null"):
        return allow_opaque
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme == "file":
        return allow_opaque
    if parsed.scheme == "tauri":
        return parsed.hostname in ("localhost", "tauri.localhost")
    return parsed.scheme in LOCAL_SCHEMES and parsed.hostname in ALLOWED_HOSTS


def origin_allowed(request):
    """Read-only policy: a request's ``Origin`` may use the bridge."""
    return origin_header_allowed(request.headers.get("Origin"))


def write_origin_allowed(request):
    """Write policy for POST endpoints (textinput/shutdown)."""
    return origin_header_allowed(request.headers.get("Origin"), allow_opaque=False)
