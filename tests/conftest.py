import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Every test must pass offline; an accidental request fails loudly."""

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
