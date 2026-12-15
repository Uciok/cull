"""Answer only requests addressed to this machine by a local name (DNS rebinding).

A page on any website may resolve its own domain to 127.0.0.1 and then call the api with that
domain in the Host header. The api can read the whole home folder, so such requests are refused.
Local names and plain IP addresses are fine: an attacker's page cannot make the browser send an
IP literal for a name it controls. Containers and Prometheus use the name "api" or a pod IP.
"""

from __future__ import annotations

import ipaddress

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import RequestResponseEndpoint

LOCAL_NAMES = frozenset({"localhost", "api"})


def host_name(header: str) -> str:
    if header.startswith("["):  # [::1]:8000
        return header[1 : header.find("]")]
    return header.rsplit(":", 1)[0] if header.count(":") == 1 else header


def is_local(header: str) -> bool:
    name = host_name(header.strip().lower())
    if name in LOCAL_NAMES:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def local_hosts_only(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not is_local(request.headers.get("host", "")):
            return Response("invalid host", status_code=400)
        return await call_next(request)
