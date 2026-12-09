"""Internal defaults for network requests."""

import socket


def _default_http_timeout() -> float:
    timeout = socket.getdefaulttimeout()
    return 30 if timeout is None else timeout
