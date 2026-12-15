"""Helpers for extracting trustworthy client metadata from a request."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.core.config import get_settings


@dataclass(frozen=True)
class ClientInfo:
    ip: str | None
    user_agent: str | None


def client_ip(request: Request) -> str | None:
    """Return the client IP, honouring ``X-Forwarded-For`` only for the configured
    number of trusted reverse proxies (e.g. Cloudflare Tunnel / Caddy). This stops
    clients from spoofing their address to evade rate limits."""
    hops = get_settings().trusted_proxy_count
    if hops > 0:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            parts = [p.strip() for p in forwarded.split(",") if p.strip()]
            if len(parts) >= hops:
                return parts[-hops][:64]
    return request.client.host[:64] if request.client else None


def client_info(request: Request) -> ClientInfo:
    ua = request.headers.get("user-agent")
    return ClientInfo(ip=client_ip(request), user_agent=ua[:512] if ua else None)
