"""The URL guard and the signature every outbound POST goes through.

Athena POSTs to addresses an operator set: a dispatch to the execution fleet
and the operator's push. Two things must hold for each, and for what Athena
receives signed:

  * Athena cannot be made to POST to an internal address (SSRF): a loopback,
    private or link-local URL, a wrong scheme or a missing host is refused,
    with a reason;
  * a signature is an HMAC over the exact body, and checking one never raises,
    whatever bytes the header carried.
"""

from athena.core import outbound


def test_is_safe_url_accepts_public_address():
    ok, _ = outbound.is_safe_url("https://93.184.216.34/hook")
    assert ok is True


def test_is_safe_url_rejects_internal_and_bad_schemes():
    bad = [
        "http://127.0.0.1/x",  # loopback
        "http://10.0.0.5/x",  # private
        "http://192.168.1.10/x",  # private
        "http://169.254.169.254/x",  # link-local (cloud metadata)
        "http://[::1]/x",  # ipv6 loopback
        "http://localhost/x",  # resolves to loopback
        "ftp://93.184.216.34/x",  # wrong scheme
        "https:///nohost",  # no host
    ]
    for url in bad:
        ok, reason = outbound.is_safe_url(url)
        assert ok is False, f"expected {url} to be rejected"
        assert reason


# --- signing ----------------------------------------------------------------


def test_signature_is_hmac_sha256_over_the_body():
    body = b'{"a":1}'
    assert outbound.sign("topsecret", body).startswith("sha256=")
    # Different secret -> different signature; same inputs -> stable signature.
    assert outbound.sign("a", body) != outbound.sign("b", body)
    assert outbound.sign("a", body) == outbound.sign("a", body)


def test_signature_verification_treats_malformed_headers_as_mismatches():
    # ASGI may decode arbitrary header bytes to non-ASCII text. Verification is a
    # total function over that untrusted value: only the exact signature passes;
    # malformed type, length, or encoding never raises.
    body = b'{"a":1}'
    signature = outbound.sign("topsecret", body)
    assert outbound.verify("topsecret", body, signature) is True
    assert outbound.verify("topsecret", body, "sha256=" + "0" * 64) is False
    assert outbound.verify("topsecret", body, "short") is False
    assert outbound.verify("topsecret", body, "sha256=ÿ") is False
    assert outbound.verify("topsecret", body, None) is False
