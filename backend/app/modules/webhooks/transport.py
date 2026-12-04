import asyncio
import hashlib
import hmac
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx


def compute_hmac_signature(secret_token: str, payload_bytes: bytes) -> str:
    digest = hmac.new(secret_token.encode(), payload_bytes, hashlib.sha256)
    return f"sha256={digest.hexdigest()}"


def callback_url(value: str) -> httpx.URL:
    # Reject ambiguous credentials, fragments and IPv6 scope IDs.
    parts = urlsplit(value)
    if (len(value) > 2048 or parts.scheme != "https" or not parts.hostname
            or parts.username is not None or parts.password is not None
            or parts.fragment or "%" in parts.netloc or "\\" in value):
        raise ValueError("Enter a public HTTPS callback URL without credentials or a fragment.")
    try:
        url = httpx.URL(value)
        _ = parts.port
    except (ValueError, httpx.InvalidURL) as exc:
        raise ValueError("Invalid webhook URL or port.") from exc
    host = url.raw_host.decode("ascii").rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("The callback requires a public hostname.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return url
    if not ip.is_global or ip.is_multicast:
        raise ValueError("The callback requires a public IP address.")
    return url


async def send_signed(target: str, body: bytes, event: str, delivery_id: str, secret: str) -> int:
    url = callback_url(target)
    host = url.raw_host.decode("ascii")
    answers = await asyncio.get_running_loop().getaddrinfo(
        host, url.port or 443, type=socket.SOCK_STREAM
    )
    addresses = [ipaddress.ip_address(answer[4][0]) for answer in answers]
    if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
        raise ValueError("The callback must resolve exclusively to public addresses.")
    # Connect to a validated address. Keep the merchant hostname for TLS and HTTP.
    headers = {
        "Host": url.netloc.decode("ascii"),
        "Content-Type": "application/json",
        "User-Agent": "NexDrop-Webhooks/1.0",
        "X-NexDrop-Event": event,
        "X-NexDrop-Delivery": delivery_id,
        "X-NexDrop-Signature": compute_hmac_signature(secret, body),
    }
    async with httpx.AsyncClient(timeout=4, follow_redirects=False, trust_env=False) as client:
        async with client.stream("POST", url.copy_with(host=str(addresses[0])),
                                 headers=headers, content=body,
                                 extensions={"sni_hostname": host}) as response:
            return response.status_code
