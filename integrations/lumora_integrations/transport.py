"""Bounded JSON HTTP transport. Redirects never receive credentials."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
from urllib.parse import urlsplit


class IntegrationError(Exception):
    """Stable public code; never include a token, URL query or remote error body."""


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def endpoint(url, public=False):
    try:
        p = urlsplit(url)
        port = p.port
        local = p.hostname == "localhost" or ipaddress.ip_address(p.hostname).is_loopback
    except ValueError:
        local = False
    try:
        p = urlsplit(url)
        _ = p.port
        if not p.hostname or p.username or p.password or p.fragment or any(c.isspace() for c in url):
            raise ValueError()
        if p.scheme != "https" and not (p.scheme == "http" and local and not public):
            raise ValueError()
    except (ValueError, TypeError):
        raise IntegrationError("INVALID_ENDPOINT") from None
    return p


def request(url, method="GET", body=None, headers=None, public=False, max_bytes=1_000_000):
    p = endpoint(url, public)
    try:
        # Pin the validated address. TLS still verifies the original hostname.
        addresses = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
        if public and any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise IntegrationError("NON_PUBLIC_ADDRESS")
        address = addresses[0][4]
        connection = http.client.HTTPSConnection(p.hostname, p.port, timeout=15) if p.scheme == "https" else http.client.HTTPConnection(p.hostname, p.port, timeout=15)
        def connect():
            sock = socket.create_connection((address[0], address[1]), timeout=15)
            if p.scheme == "https":
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=p.hostname)
            connection.sock = sock
        connection.connect = connect
        try:
            path = (p.path or "/") + ("?" + p.query if p.query else "")
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            data = response.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise IntegrationError("RESPONSE_TOO_LARGE")
            return response.status, dict((k.lower(), v) for k, v in response.getheaders()), data
        finally:
            connection.close()
    except IntegrationError:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        raise IntegrationError("TRANSPORT_FAILED") from None


def profile(name="LUMORA", environ=None):
    import os
    env = os.environ if environ is None else environ
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name):
        raise IntegrationError("INVALID_PROFILE")
    url = env.get(name + "_API_URL", "")
    p = endpoint(url)
    token = env.get(name + "_AUTOMATION_TOKEN", "")
    if p.query or not re.fullmatch(r"lmn_[A-Za-z0-9_-]{20,80}", token):
        raise IntegrationError("INVALID_PROFILE_CONFIGURATION")
    return url.rstrip("/") + "/", token
