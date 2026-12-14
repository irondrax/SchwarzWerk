"""Netzwerksperre: verhindert jede ausgehende Verbindung aus diesem Prozess."""
import socket


class NetworkBlockedError(RuntimeError):
    pass


def _blocked(*_a, **_k):
    raise NetworkBlockedError("SchwarzWerk arbeitet offline – Netzwerkzugriff ist gesperrt.")


def block_network() -> None:
    socket.socket.connect = _blocked  # type: ignore[assignment]
    socket.socket.connect_ex = _blocked  # type: ignore[assignment]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]
