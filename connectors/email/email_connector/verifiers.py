"""The real signature checks of the SNS and SendGrid webhooks (DSC-026, contract section 5), over ``cryptography``.

SNS (docs.aws.amazon.com/sns/latest/dg/sns-verify-signature-of-message.html and
sns-verify-signature-of-message-verify-message-signature.html, both 2026-12-24): SHA256withRSA over the joined
fields (sns.py), under a certificate fetched over HTTPS from Amazon's own host, issued to SNS, with a valid chain of
trust. The names on that certificate are the ones Amazon's own library expects (tests/vectors/PROVENANCE.md).
SendGrid (twilio.com/docs/sendgrid/for-developers/tracking-events/getting-started-event-webhook-security-features,
2026-12-24): ECDSA with SHA-256 over the timestamp header followed by the raw body, both signature and key in base64.

This module holds no key and signs nothing. The deployment gives it Amazon's root and intermediate certificates.
"""

import base64
import http.client
import re
import socket
import ssl
import threading
import time
from datetime import timedelta
from urllib.parse import urlencode

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

from .errors import VerificationUnavailable

MAX_ANSWER = 64 * 1024
STEP_SECONDS, TOTAL_SECONDS = 3, 6  # one network step, one answer: SNS waits about 15 s for us, for at most two answers
FETCHES, FETCHES_EACH = 16, 2  # waited for at the same time, in all and for one tenant: forged messages for one hold back no other
KEEP, KEPT = timedelta(hours=24), 16  # how long, and how many, trusted certificates are remembered


def _fetch(conn, path, end, opened, bodies):
    """Put the body of a usable answer into ``bodies``, or nothing; the connection into ``opened``."""
    try:
        conn.connect()
        opened.append(conn.sock)  # http.client forgets it as soon as an answer says "close"
        if time.monotonic() >= end:  # https_get has given up already and had no connection to cut
            return
        conn.request("GET", path)
        answer = conn.getresponse()  # http.client never follows a redirect
        body = answer.read(MAX_ANSWER + 1)
        if answer.status == 200 and len(body) <= MAX_ANSWER and not answer.length and time.monotonic() < end:
            bodies.append(body)
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        conn.close()


def https_get(host, path):
    """The body of ``https://host/path``: status 200 only, no redirect, bounded in size and time, else unavailable.

    The time holds for the whole call. A name lookup, a connection being made and a TLS handshake cannot be cut from
    outside, so the call runs in a thread of its own. One that is late is cut off if it is connected. Else its thread
    stays until the system gives up the lookup, or ``STEP_SECONDS`` for each address tried and for the handshake are
    over, and then asks for nothing. The caller, and with it the place of the fetch, does not wait for that.
    """
    conn = http.client.HTTPSConnection(host, timeout=STEP_SECONDS, context=ssl.create_default_context())
    end, opened, bodies = time.monotonic() + TOTAL_SECONDS, [], []
    worker = threading.Thread(target=_fetch, args=(conn, path, end, opened, bodies), daemon=True)
    try:
        worker.start()
        worker.join(max(0, end - time.monotonic()))
        if bodies:
            return bodies[0]
        for sock in opened:
            sock.shutdown(socket.SHUT_RDWR)
    except (OSError, RuntimeError):  # closed already, or no thread to be had
        pass
    raise VerificationUnavailable("no usable answer")


def _matches(key, signature, signed, *how):
    """False only for a wrong signature. Whatever else goes wrong is raised: the check did not take place."""
    try:
        raw = base64.b64decode(signature, validate=True)
    except ValueError:
        return False
    try:
        key.verify(raw, signed, *how)
    except InvalidSignature:
        return False
    return True


def verify_sendgrid(public_key, signed, signature):
    key = serialization.load_der_public_key(base64.b64decode(public_key, validate=True))
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.key_size < 256:
        raise VerificationUnavailable("stored key")
    return _matches(key, signature, signed, ec.ECDSA(hashes.SHA256()))


def signed_by(certificate, signed, signature):
    key = certificate.public_key()
    if not isinstance(key, rsa.RSAPublicKey):
        raise VerificationUnavailable("not an RSA certificate")
    return _matches(key, signature, signed, padding.PKCS1v15(), hashes.SHA256())


class SnsSignatures:
    """Checks SNS signatures and confirms SNS subscriptions. Every address is built here from the pinned region."""

    def __init__(self, roots, intermediates=b"", get=https_get):
        self._roots = Store(x509.load_pem_x509_certificates(roots))
        self._intermediates = x509.load_pem_x509_certificates(intermediates) if intermediates else []
        self._get, self._kept, self._fetching = get, {}, []
        self._lock = threading.Lock()

    def verify(self, signer, signed, signature):
        """``signer`` is (tenant, region of the pinned topic, certificate file name, now), the last three from sns.envelope."""
        return signed_by(self._certificate(*signer), signed, signature)

    def _place(self, tenant):
        """Take a place for one fetch, given back by ``self._fetching.remove(tenant)``; False if there is none."""
        with self._lock:
            if len(self._fetching) >= FETCHES or self._fetching.count(tenant) >= FETCHES_EACH:
                return False
            self._fetching.append(tenant)
            return True

    def _certificate(self, tenant, region, name, now):
        """The certificate, its chain checked at ``now`` on every use, also when its text is remembered."""
        at, pem = self._kept.get((region, name), (None, None))
        if at is None or not at <= now < at + KEEP:
            if self._place(tenant):
                try:
                    at, pem = now, self._get("sns.%s.amazonaws.com" % region, "/" + name)
                finally:
                    with self._lock:
                        self._fetching.remove(tenant)
            elif pem is None:  # else the kept text serves a little longer: it is checked below like a new one
                raise VerificationUnavailable("too many fetches")
        certificate = self._trusted(pem, region, now)
        with self._lock:  # only what passed is remembered, so a forged file name never fills the memory
            if len(self._kept) >= KEPT:
                self._kept.clear()
            self._kept[(region, name)] = (at, pem)
        return certificate

    def _trusted(self, pem, region, now):
        """Fail as unavailable: a bad file on Amazon's own host means our list of authorities is old, or a fault there."""
        try:
            leaf, *served = x509.load_pem_x509_certificates(pem)
        except ValueError:
            raise VerificationUnavailable("not a certificate") from None
        for name in ("sns.amazonaws.com", "sns-signing.%s.amazonaws.com" % region):
            verifier = PolicyBuilder().store(self._roots).time(now).build_server_verifier(x509.DNSName(name))
            try:
                verifier.verify(leaf, served + self._intermediates)
                return leaf
            except VerificationError:
                continue
        raise VerificationUnavailable("certificate not trusted")

    def confirm(self, region, topic_arn, token):
        """ConfirmSubscription (docs.aws.amazon.com/sns/latest/api/API_ConfirmSubscription.html, 2026-12-24)."""
        query = urlencode({"Action": "ConfirmSubscription", "TopicArn": topic_arn, "Token": token, "Version": "2010-03-31"})
        found = re.search(rb"<SubscriptionArn>\s*(%s:[0-9a-f-]{36})\s*</SubscriptionArn>" % re.escape(topic_arn.encode()),
                          self._get("sns.%s.amazonaws.com" % region, "/?" + query))
        if found is None:
            raise VerificationUnavailable("subscription not confirmed")
        return found.group(1).decode()


def real_verifiers(roots, intermediates=b"", get=https_get):
    """The ``verifiers`` of receive_webhook; ``roots`` and ``intermediates`` are PEM text from the deployment."""
    amazon = SnsSignatures(roots, intermediates, get)
    return {"sns_signature_v2": amazon.verify, "sns_confirm": amazon.confirm, "ecdsa_signed_timestamp": verify_sendgrid}
