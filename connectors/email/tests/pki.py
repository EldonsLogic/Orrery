"""Test keys and certificates, made fresh in memory for each test run (nothing is stored in the repo)."""

import base64
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

START, END = datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2027, 12, 31, tzinfo=timezone.utc)
USAGES = ("digital_signature", "content_commitment", "key_encipherment", "data_encipherment", "key_agreement",
          "key_cert_sign", "crl_sign", "encipher_only", "decipher_only")


def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _name(text):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


class Authority:
    """A certificate authority: a root when ``issuer`` is None, else an intermediate."""

    def __init__(self, name, issuer=None):
        self.key, self.name = rsa_key(), _name(name)
        self.cert = self._sign(issuer or self, self.name, self.key.public_key(), START, END, None)

    def _sign(self, issuer, subject, public_key, start, end, dns):
        used = ("key_cert_sign", "crl_sign") if dns is None else ("digital_signature", "key_encipherment")
        issuer_key = issuer.key.public_key()
        b = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer.name).public_key(public_key)
             .serial_number(x509.random_serial_number()).not_valid_before(start).not_valid_after(end)
             .add_extension(x509.BasicConstraints(ca=dns is None, path_length=None), critical=True)
             .add_extension(x509.KeyUsage(**{u: u in used for u in USAGES}), critical=True)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key), critical=False))
        if dns is not None:
            b = (b.add_extension(x509.SubjectAlternativeName([x509.DNSName(d) for d in dns]), critical=False)
                 .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False))
        return b.sign(issuer.key, hashes.SHA256())

    def issue(self, dns, key, start=START, end=END):
        return self._sign(self, _name(dns), key.public_key(), start, end, [dns])


def pem(*certs):
    return b"".join(c.public_bytes(serialization.Encoding.PEM) for c in certs)


def key_pem(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def rsa_sign(key, data, digest=None):
    return base64.b64encode(key.sign(data, padding.PKCS1v15(), digest or hashes.SHA256())).decode()


def ec_key(curve=None):
    return ec.generate_private_key(curve or ec.SECP256R1())


def ec_sign(key, data):
    return base64.b64encode(key.sign(data, ec.ECDSA(hashes.SHA256()))).decode()


def public_key_text(key):
    """The base64 text a provider's settings page shows (DER, no PEM header)."""
    return base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()


__all__ = ["Authority", "START", "END", "ec_key", "ec_sign", "key_pem", "pem", "public_key_text", "rsa_key",
           "rsa_sign", "timedelta"]
