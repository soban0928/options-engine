import ipaddress
import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    """Every test must pass offline; an accidental request fails loudly.

    Browser tests may reach this computer, where the test server runs, and nothing else.
    """
    connect = socket.socket.connect
    local_allowed = request.node.get_closest_marker("browser") is not None

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    def local_only(self, address):
        if not (isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback):
            refuse()
        return connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", local_only if local_allowed else refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
