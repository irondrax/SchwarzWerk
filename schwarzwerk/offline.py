"""Netzwerksperre: verhindert jede ausgehende Verbindung aus diesem Prozess.

Einzige Ausnahme: die vom Benutzer per Knopfdruck gestartete Update-Prüfung, und auch
dann nur zu den GitHub-Servern (siehe ``allow_update_hosts``). Dokumentdaten werden nie gesendet.
"""
import socket
import threading
from contextlib import contextmanager

UPDATE_HOSTS = {"api.github.com", "github.com", "objects.githubusercontent.com",
                "release-assets.githubusercontent.com", "codeload.github.com"}

_state = threading.local()
_orig = {}


class NetworkBlockedError(RuntimeError):
    pass


def _allowed() -> bool:
    return getattr(_state, "allowed", False)


def _err():
    raise NetworkBlockedError("SchwarzWerk arbeitet offline – Netzwerkzugriff ist gesperrt.")


def _proxy_hosts() -> set[str]:
    """Vom System konfigurierter Proxy (z. B. Firmennetz) – nötig, um GitHub zu erreichen."""
    import urllib.parse
    import urllib.request
    hosts = set()
    for url in urllib.request.getproxies().values():
        h = urllib.parse.urlsplit(url if "://" in url else "http://" + url).hostname
        if h:
            hosts.add(h.lower())
    return hosts


def _getaddrinfo(host, *a, **k):
    if _allowed() and isinstance(host, str) and host.lower() in UPDATE_HOSTS | _proxy_hosts():
        return _orig["getaddrinfo"](host, *a, **k)
    _err()


def _connect(self, *a, **k):
    if _allowed():
        return _orig["connect"](self, *a, **k)
    _err()


def _connect_ex(self, *a, **k):
    if _allowed():
        return _orig["connect_ex"](self, *a, **k)
    _err()


def block_network() -> None:
    if _orig:
        return
    _orig.update(getaddrinfo=socket.getaddrinfo, connect=socket.socket.connect,
                 connect_ex=socket.socket.connect_ex)
    socket.getaddrinfo = _getaddrinfo
    socket.socket.connect = _connect  # type: ignore[assignment]
    socket.socket.connect_ex = _connect_ex  # type: ignore[assignment]


@contextmanager
def allow_update_hosts():
    """Nur im aktuellen Thread und nur für GitHub-Hosts (Namensauflösung wird geprüft)."""
    _state.allowed = True
    try:
        yield
    finally:
        _state.allowed = False
