"""Outbound POSTs: what Athena sends to a URL an operator set.

A dispatch to the execution fleet and the operator's push both POST to an
address from configuration, and a forge event arrives signed. Three things
they share live here:

  * ``is_safe_url``: the SSRF guard. A URL that resolves to a private,
    loopback or link-local address is refused, unless its host is named in
    ``ATHENA_EGRESS_PRIVATE_HOSTS``;
  * ``sign`` and ``verify``: the HMAC a receiver checks, and that Athena checks
    on what it receives;
  * ``urllib_poster``: the POST itself, with the connection pinned to the
    address the guard resolved, a timeout, and a bound on the response read.
"""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import hmac
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlparse

from athena import config

# How much of a receiver's 2xx response body the poster keeps. Enough for any
# contract payload (dispatch acceptance is a one-key JSON object); a bound so a
# misbehaving receiver cannot make Athena buffer megabytes per delivery.
_MAX_RESPONSE_BODY_BYTES = 64 * 1024


# --- SSRF guard -------------------------------------------------------------


class _UnsafeAddress(Exception):
    """A URL resolved to an address Athena must not connect to (SSRF guard)."""


def _host_exempt(host: str) -> bool:
    """Whether the operator explicitly allowed this exact host to resolve private.

    Read at call time so a test or reconfigured process sees the current list.
    Exact, case-insensitive hostname match — no wildcards, no ranges — against
    ``ATHENA_EGRESS_PRIVATE_HOSTS``, which is set in the process environment: the
    same trust channel as the secrets themselves, never an API a caller could
    reach. An exemption skips only the address-class
    check; resolution is still required and delivery still pins to the resolved
    address, so an exempt name cannot be combined with a redirect or a rebind to
    reach a host the operator did not name.
    """
    return host.strip().lower() in config.EGRESS_PRIVATE_HOSTS


# Two internal ranges the ipaddress properties below do NOT cover (verified against
# CPython 3.12: both classify as neither private nor reserved). Shared address space
# (RFC 6598, carrier-grade NAT) matters doubly here because it is the range Tailscale
# assigns — deployment.py's _TAILSCALE_V4 is this same network — so on Athena's own
# primary deployment shape it addresses OTHER TAILNET NODES, exactly the peers the
# egress policy exists to keep behind the ATHENA_EGRESS_PRIVATE_HOSTS opt-in.
# Site-local IPv6 (RFC 3879) is deprecated, but deprecated means routers still honor
# it, not that it stopped addressing internal networks.
_SHARED_ADDRESS_SPACE_V4 = ipaddress.ip_network("100.64.0.0/10")
_SITE_LOCAL_V6 = ipaddress.ip_network("fec0::/10")


def _address_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Whether an IP is one we refuse to POST to: private, loopback, link-local
    (which includes the 169.254.169.254 cloud-metadata endpoint), reserved,
    multicast, unspecified, CGNAT/tailnet shared space, or IPv6 site-local. The
    single owner of the address policy — both the registration-time is_safe_url
    and the delivery-time connect consult it, so the two can never disagree about
    what "internal" means.

    IPv6 forms that EMBED an IPv4 address (IPv4-mapped ::ffff:a.b.c.d, 6to4, teredo)
    are decoded to that IPv4 before classifying: the kernel routes them to the v4
    target, so an attacker could otherwise smuggle an internal v4 (e.g.
    ::ffff:169.254.169.254) past the policy. Decoding here also makes the decision
    independent of the interpreter — CPython only began delegating mapped-address
    classification to the embedded v4 in 3.12.4, and never does so for 6to4.
    Because the decode runs first, an embedded CGNAT address (::ffff:100.64.0.1)
    lands in the v4 membership check like any other smuggled v4."""
    if ip.version == 6:
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip.teredo is not None:
            embedded = ip.teredo[1]  # the (attacker-chosen) client IPv4
        if embedded is not None:
            ip = embedded
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or (ip.version == 4 and ip in _SHARED_ADDRESS_SPACE_V4)
        or (ip.version == 6 and ip in _SITE_LOCAL_V6)
    )


def is_safe_url(url: str) -> tuple[bool, str]:
    """Whether Athena may POST to this URL. Returns (ok, reason).

    The app makes the request, so an attacker who can register a URL could probe
    the internal network or the cloud metadata endpoint (classic SSRF). We require
    http/https and reject any host that resolves to a private, loopback, link-local,
    reserved, multicast, or unspecified address — unless the operator explicitly
    named that exact host in ``ATHENA_EGRESS_PRIVATE_HOSTS`` (see
    :func:`_host_exempt`; a self-hosted deployment's executor or webhook receiver
    legitimately lives at a loopback/LAN/tailnet address). This is the first-line
    check, run at registration and before every delivery pass. It is necessary but
    not sufficient on its own: the delivery poster re-validates and PINS the
    connection to the vetted IP (see _safe_connect_target) so a record flipped to an
    internal IP after this check — or a redirect to one — still cannot be reached."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False, "invalid url"
    if parsed.scheme not in ("http", "https"):
        return False, "url must be http or https"
    host = parsed.hostname
    if not host:
        return False, "url has no host"
    try:
        # .port parses lazily and raises on an out-of-range / non-numeric port.
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return False, "invalid port"
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        # gaierror: no such host. UnicodeError: a pathological IDNA hostname. Both
        # are "can't safely resolve" — fail closed rather than let the exception
        # escape and abort the whole delivery pass.
        return False, "host does not resolve"
    if not _host_exempt(host):
        for info in infos:
            if _address_blocked(ipaddress.ip_address(info[4][0])):
                return False, "url resolves to a disallowed (internal) address"
    return True, ""


def _safe_connect_target(host: str, port: int) -> tuple[int, tuple]:
    """Resolve host and return one validated ``(family, sockaddr)`` to connect to.

    Fails closed: EVERY resolved address must be public, so a split public/internal
    DNS answer can't let the connect pick the internal one. The caller then connects
    to exactly this address with no further hostname lookup — so DNS rebinding (a
    record that flips to an internal IP between is_safe_url and delivery) is defeated:
    the address we vetted is the address we talk to. Raises _UnsafeAddress otherwise."""
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise _UnsafeAddress("host does not resolve") from exc
    if not _host_exempt(host):
        for info in infos:
            if _address_blocked(ipaddress.ip_address(info[4][0])):
                raise _UnsafeAddress("url resolves to a disallowed (internal) address")
    return infos[0][0], infos[0][4]


# --- signing ----------------------------------------------------------------


def sign(secret: str, body: bytes) -> str:
    """The webhook signature header value: 'sha256=<hex HMAC of the body>'.

    The receiver recomputes this with its copy of the secret and a constant-time
    compare; a mismatch means the payload wasn't sent by us (or was tampered)."""
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify(secret: str, body: bytes, provided: object) -> bool:
    """Verify one signature without letting malformed header text escape.

    ASGI decodes header bytes to text before the application sees them. A raw
    non-ASCII value therefore reaches Python as a ``str`` that
    :func:`hmac.compare_digest` refuses to compare with another ``str``. Normalize
    both sides to fixed-length ASCII bytes so every malformed value is simply a
    failed authentication, never a 500.
    """
    expected = sign(secret, body).encode("ascii")
    if not isinstance(provided, str):
        candidate = b"\0" * len(expected)
    else:
        try:
            encoded = provided.encode("ascii")
        except UnicodeEncodeError:
            encoded = b""
        candidate = encoded if len(encoded) == len(expected) else b"\0" * len(expected)
    return hmac.compare_digest(candidate, expected)


# --- the POST ---------------------------------------------------------------


Poster = Callable[[str, bytes, dict], "tuple[bool, str | None]"]


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """An HTTPConnection that dials a pre-validated IP instead of re-resolving
    ``self.host``. ``self.host`` stays the hostname so the Host header is still
    correct; only the socket target is pinned."""

    def __init__(self, host: str, port: int, *, pinned_ip: str, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._pinned_ip = pinned_ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        # Match http.client.HTTPConnection.connect, which disables Nagle for latency.
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS twin: dial the pinned IP, but validate the certificate against the
    ORIGINAL hostname (``server_hostname=self.host``) so pinning never weakens TLS —
    the cert must still match the name the operator registered, not the raw IP."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        pinned_ip: str,
        timeout: float,
        context: ssl.SSLContext,
    ):
        super().__init__(host, port, timeout=timeout, context=context)
        self._pinned_ip = pinned_ip
        self._ssl_context = context

    def connect(self) -> None:
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = self._ssl_context.wrap_socket(sock, server_hostname=self.host)


def urllib_poster(timeout: float) -> Poster:
    """A real Poster backed by the stdlib http.client. Bound to a per-request timeout
    so one slow receiver can't stall the delivery loop.

    Hardened against SSRF at DELIVERY time, not just registration — is_safe_url alone
    leaves two holes that this closes:
      * It resolves + validates the host and connects to that EXACT IP, so a DNS
        record that rebinds to an internal address after is_safe_url can't be reached.
      * It does NOT follow redirects — a 3xx (e.g. 302 -> http://169.254.169.254/) is a
        delivery failure, never an internal fetch. (http.client, unlike urllib's opener,
        never auto-follows, so refusing is simply the default here.)
    Any non-2xx or transport error is a failure with a short reason. Egress is DIRECT:
    unlike urllib's opener this ignores HTTP(S)_PROXY, on purpose — a forward proxy
    would re-resolve the host and break the IP pin that defeats rebinding."""

    def _post(url: str, body: bytes, headers: dict) -> tuple[bool, str | None]:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False, "url must be http or https"
        host = parsed.hostname
        if not host:
            return False, "url has no host"
        try:
            # .port raises on an out-of-range / non-numeric port; a bad row must be a
            # clean per-delivery failure, never an exception that aborts the pass.
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError:
            return False, "invalid port"
        try:
            _family, sockaddr = _safe_connect_target(host, port)
        except _UnsafeAddress as exc:
            return False, str(exc)
        pinned_ip = sockaddr[0]
        target = parsed.path or "/"
        if parsed.query:
            target += "?" + parsed.query
        # Build the connection INSIDE the try so a TLS-context or construction error
        # also degrades to a normal (False, reason) delivery failure.
        conn: http.client.HTTPConnection | None = None
        try:
            if parsed.scheme == "https":
                conn = _PinnedHTTPSConnection(
                    host,
                    port,
                    pinned_ip=pinned_ip,
                    timeout=timeout,
                    context=ssl.create_default_context(),
                )
            else:
                conn = _PinnedHTTPConnection(
                    host, port, pinned_ip=pinned_ip, timeout=timeout
                )
            conn.request("POST", target, body=body, headers=headers)
            response = conn.getresponse()
            code = response.status
            # Drain (bounded) so the connection closes cleanly — and KEEP it: a
            # receiver's 2xx body can carry contract data. Dispatch acceptance
            # returns {"icarus_run_id": ...}, and discarding it here meant Athena
            # silently correlated every real executor by the fallback key while
            # the executor called back under the run id it had actually announced
            # — found the first time a real counterparty spoke the contract, not
            # by the stub posters, which all returned their bodies.
            payload = response.read(_MAX_RESPONSE_BODY_BYTES)
            if 200 <= code < 300:
                return True, payload.decode("utf-8", "replace") if payload else None
            if 300 <= code < 400:
                # A redirect is refused, never followed: the Location could point at an
                # internal address the registration check never saw.
                return False, f"refused redirect (http {code})"
            return False, f"http {code}"
        except Exception as exc:  # noqa: BLE001 — any transport error is just a failed delivery
            return False, str(exc)[:200]
        finally:
            if conn is not None:
                conn.close()

    return _post
