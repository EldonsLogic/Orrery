"""DSC-026: the real SNS and SendGrid signature checks, the certificate fetch and the SNS subscription step.

Keys and certificates are made in memory (pki.py); the only fixed samples are the ones the providers publish
themselves (vectors/PROVENANCE.md). No provider is called: the fetch talks to a TLS server on 127.0.0.1 only.
"""

import http.server
import json
import socket
import ssl
import sys
import threading
import time
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pki  # noqa: E402
from email_connector import sns, verifiers  # noqa: E402
from email_connector.errors import VerificationUnavailable  # noqa: E402
from email_connector.webhook import receive_webhook  # noqa: E402
from test_send_gate import OTHER, T  # noqa: E402
from test_webhooks import (CERT, CONFIG, EP, NOW, TOPIC, active, audit_codes, iso, request, sns_string,  # noqa: E402
                           wh_store)

VECTORS = json.loads((Path(__file__).parent / "vectors" / "published_vectors.json").read_text())
REGION = "me-south-1"
SNS, SENDGRID = "sns_signature_v2", "ecdsa_signed_timestamp"
ROOT = pki.Authority("Test Root")
MIDDLE = pki.Authority("Test Intermediate", ROOT)
STRANGER = pki.Authority("Other Root")
SIGNER = pki.rsa_key()
LEAF = MIDDLE.issue("sns-signing.%s.amazonaws.com" % REGION, SIGNER)
TOKEN = "test2336412f37" * 5


class Aws:
    """Stands in for Amazon's host: answers the certificate and ConfirmSubscription, and keeps every call."""

    def __init__(self, body=None):
        self.body, self.calls, self.fail = pki.pem(LEAF) if body is None else body, [], False
        self.arn = TOPIC + ":2bcfbf39-05c3-41de-beaa-fcfcc21c8f55"

    def __call__(self, host, path):
        self.calls.append((host, path))
        if self.fail:
            raise VerificationUnavailable("down")
        if path.startswith("/?"):
            return ("<ConfirmSubscriptionResponse><ConfirmSubscriptionResult><SubscriptionArn>%s</SubscriptionArn>"
                    "</ConfirmSubscriptionResult></ConfirmSubscriptionResponse>" % self.arn).encode()
        return self.body


def real(aws, root=ROOT, middle=MIDDLE):
    return verifiers.real_verifiers(pki.pem(root.cert), pki.pem(middle.cert) if middle else b"", get=aws)


def signed(env, key=SIGNER, digest=None):
    """The request Amazon would send for ``env``, signed as the verify-signature page describes."""
    names = sorted(n for n in ("Message", "MessageId", "Subject", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type")
                   if n in env)
    text = "".join("%s\n%s\n" % (n, env[n]) for n in names).encode()
    return {"headers": {}, "sourceIp": "198.51.100.7",
            "body": json.dumps(dict(env, Signature=pki.rsa_sign(key, text, digest))).encode()}


def bounce(**kw):
    return json.loads(request(SNS, "bounced", **kw)["body"])


def receive(store, req, checks, now=NOW):
    return receive_webhook(store, EP, req, CONFIG, now, checks)


# --- the providers' own published samples ------------------------------------------------------------------

def test_the_published_sns_sample_verifies_under_its_published_certificate():
    env = VECTORS["sns"]["envelope"]
    _, _, text = sns.envelope(json.dumps(env).encode(), env["TopicArn"], sns.when(env["Timestamp"]))
    from cryptography import x509
    leaf = x509.load_pem_x509_certificate("\n".join(VECTORS["sns"]["certificate"]).encode())
    assert verifiers.signed_by(leaf, text, env["Signature"]) is True
    assert verifiers.signed_by(leaf, text.replace(b"version 2", b"version 3"), env["Signature"]) is False


def test_the_published_sendgrid_sample_verifies_and_its_changed_copies_do_not():
    v = VECTORS["sendgrid"]
    data = (v["timestamp"] + v["payload"]).encode()
    assert verifiers.verify_sendgrid(v["publicKey"], data, v["signature"]) is True
    assert verifiers.verify_sendgrid(v["otherPublicKey"], data, v["signature"]) is False
    assert verifiers.verify_sendgrid(v["publicKey"], data, v["otherSignature"]) is False
    assert verifiers.verify_sendgrid(v["publicKey"], ("timestamp" + v["payload"]).encode(), v["signature"]) is False
    assert verifiers.verify_sendgrid(v["publicKey"], data.rstrip(b"\r\n"), v["signature"]) is False  # raw bytes count
    with pytest.raises(VerificationUnavailable):
        verifiers.verify_sendgrid(pki.public_key_text(pki.rsa_key()), data, v["signature"])


# --- SendGrid through the receiver ---------------------------------------------------------------------------

def sendgrid(key, **kw):
    req = request(SENDGRID, "bounced", **kw)
    ts = req["headers"]["x-twilio-email-event-webhook-timestamp"]
    req["headers"]["x-twilio-email-event-webhook-signature"] = pki.ec_sign(key, ts.encode() + req["body"])
    return req


def sendgrid_store(key):
    s = wh_store(SENDGRID)
    s.webhook_secrets[(T, "con_main")] = {"publicKey": pki.public_key_text(key)}
    return s


def test_a_sendgrid_batch_signed_with_the_connections_key_is_applied():
    key = pki.ec_key()
    s = sendgrid_store(key)
    assert receive(s, sendgrid(key), real(Aws())) == 200 and active(s, "hard_bounce")


@pytest.mark.parametrize("change", ["key", "body", "timestamp", "signature_text", "old"])
def test_a_sendgrid_request_that_does_not_check_out_changes_nothing(change):
    key = pki.ec_key()
    s = sendgrid_store(key)
    req = sendgrid(pki.ec_key() if change == "key" else key,
                   **({"signed_at": NOW - timedelta(seconds=301)} if change == "old" else {}))
    headers = req["headers"]
    if change == "body":
        req["body"] = req["body"].replace(b"5.1.1", b"5.1.2")
    if change == "timestamp":
        headers["x-twilio-email-event-webhook-timestamp"] = str(int(NOW.timestamp()) - 1)
    if change == "signature_text":
        headers["x-twilio-email-event-webhook-signature"] = "not base64 ٣"
    assert receive(s, req, real(Aws())) == 401
    assert not s.suppressions and audit_codes(s) == ["EML-001"]


@pytest.mark.parametrize("stored", ["rsa", "small_curve", "text", "der"])
def test_a_stored_sendgrid_key_that_cannot_check_anything_is_503_not_a_refusal(stored):
    key = pki.ec_key(ec.SECP192R1()) if stored == "small_curve" else pki.ec_key()
    s = sendgrid_store(key)
    text = {"rsa": pki.public_key_text(pki.rsa_key()), "small_curve": pki.public_key_text(key), "text": "not base64", "der": "AAAA"}
    s.webhook_secrets[(T, "con_main")] = {"publicKey": text[stored]}
    assert receive(s, sendgrid(key), real(Aws())) == 503
    assert not s.suppressions and audit_codes(s) == ["verification_unavailable"]


# --- SNS through the receiver --------------------------------------------------------------------------------

def test_an_sns_bounce_signed_under_a_trusted_certificate_is_applied_and_the_certificate_is_kept():
    s, aws = wh_store(SNS), Aws()
    checks = real(aws)
    assert receive(s, signed(bounce()), checks) == 200 and active(s, "hard_bounce")
    assert receive(s, signed(bounce(eid="ev_2")), checks) == 200
    assert aws.calls == [("sns.me-south-1.amazonaws.com", "/SimpleNotificationService-synthetic.pem")]


def test_the_certificate_named_for_the_older_regions_is_accepted():
    aws = Aws(pki.pem(MIDDLE.issue("sns.amazonaws.com", SIGNER)))
    assert receive(wh_store(SNS), signed(bounce()), real(aws)) == 200


def test_an_intermediate_served_with_the_certificate_is_used():
    aws = Aws(pki.pem(LEAF, MIDDLE.cert))
    assert receive(wh_store(SNS), signed(bounce()), real(aws, middle=None)) == 200


@pytest.mark.parametrize("change", [
    {"Message": "{}"}, {"MessageId": "ev_other"}, {"Timestamp": iso(NOW - timedelta(seconds=1))}, {"Subject": "added"}])
def test_an_sns_message_changed_after_signing_is_refused(change):
    s, req = wh_store(SNS), signed(bounce())
    req["body"] = json.dumps(dict(json.loads(req["body"]), **change)).encode()
    assert receive(s, req, real(Aws())) == 401 and not s.suppressions


@pytest.mark.parametrize("signature", [None, 7, ["x"], "", "not base64 \u0663"])
def test_an_sns_signature_that_is_no_signature_is_refused(signature):
    s, req = wh_store(SNS), signed(bounce())
    req["body"] = json.dumps(dict(json.loads(req["body"]), Signature=signature)).encode()
    assert receive(s, req, real(Aws())) == 401 and audit_codes(s) == ["EML-001"]


def test_an_sns_message_signed_by_another_key_or_with_sha1_is_refused():
    s = wh_store(SNS)
    assert receive(s, signed(bounce(), key=pki.rsa_key()), real(Aws())) == 401
    assert receive(s, signed(bounce(), digest=hashes.SHA1()), real(Aws())) == 401
    assert not s.suppressions


@pytest.mark.parametrize("url", [
    "https://sns.me-central-1.amazonaws.com/x.pem",  # a real Amazon host, but not the region of the pinned topic
    "https://sns.me-south-1.amazonaws.com.evil.test/x.pem", "https://evil.test/sns.me-south-1.amazonaws.com/x.pem",
    "https://sns.me-south-1.amazonaws.com@evil.test/x.pem", "https://sns.me-south-1.amazonaws.com:8443/x.pem",
    "https://sns.me-south-1.amazonaws.com/a/../x.pem", "https://sns.me-south-1.amazonaws.com/x.pem?a=1",
    "https://sns.me-south-1.amazonaws.com/x.pem#a", "https://sns.me-south-1.amazonaws.com/x.pem\n",
    "http://sns.me-south-1.amazonaws.com/x.pem", "https://bucket.s3.amazonaws.com/x.pem",
    "https://SNS.me-south-1.amazonaws.com/x.pem", "https://169.254.169.254/x.pem", "file:///etc/x.pem"])
def test_a_certificate_address_elsewhere_is_refused_and_never_fetched(url):
    s, aws = wh_store(SNS), Aws()
    assert receive(s, signed(dict(bounce(), SigningCertURL=url)), real(aws)) == 401
    assert aws.calls == [] and not s.suppressions


def test_an_unknown_topic_is_refused_before_any_fetch():
    s, aws = wh_store(SNS), Aws()
    assert receive(s, signed(bounce(topic=TOPIC + "x")), real(aws)) == 401 and aws.calls == []


@pytest.mark.parametrize("body", [
    pki.pem(STRANGER.issue("sns-signing.me-south-1.amazonaws.com", SIGNER)),  # an authority we do not trust
    pki.pem(pki.Authority("Test Intermediate").issue("sns-signing.me-south-1.amazonaws.com", SIGNER)),  # same name only
    pki.pem(MIDDLE.issue("sns-signing.me-central-1.amazonaws.com", SIGNER)),  # another region's name
    pki.pem(MIDDLE.issue("evil.test", SIGNER)),
    pki.pem(MIDDLE.issue("sns.amazonaws.com", SIGNER, end=NOW - timedelta(days=1))),
    pki.pem(MIDDLE.issue("sns.amazonaws.com", SIGNER, start=NOW + timedelta(days=1))),
    b"<html>not a certificate</html>", b""], ids=["stranger", "same_name", "region", "name", "expired", "future", "html", "empty"])
def test_without_a_trusted_certificate_nothing_is_applied_and_amazon_is_asked_to_send_again(body):
    """503, as Amazon sends again only after 429 and 5xx; 401 would lose the bounce for good."""
    s, aws = wh_store(SNS), Aws(body)
    checks = real(aws)
    assert receive(s, signed(bounce()), checks) == 503
    assert not s.suppressions and s.audit[-1]["code"] == "verification_unavailable" and s.audit[-1]["alert"] is True
    aws.body = pki.pem(LEAF)  # nothing bad was kept: the next delivery is applied
    assert receive(s, signed(bounce()), checks) == 200 and active(s, "hard_bounce")


def test_an_outage_of_the_certificate_host_is_503_then_applied():
    s, aws = wh_store(SNS), Aws()
    aws.fail, checks = True, real(aws)
    assert receive(s, signed(bounce()), checks) == 503 and not s.suppressions
    aws.fail = False
    assert receive(s, signed(bounce()), checks) == 200 and active(s, "hard_bounce")


def test_a_kept_certificate_is_checked_again_on_each_use_and_fetched_again_after_a_day():
    leaf = MIDDLE.issue("sns.amazonaws.com", SIGNER, end=NOW + timedelta(hours=2))
    s, aws = wh_store(SNS), Aws(pki.pem(leaf))
    checks = real(aws)
    assert receive(s, signed(bounce()), checks) == 200
    later = NOW + timedelta(hours=3)
    assert receive(s, signed(dict(bounce(eid="ev_2"), Timestamp=iso(later))), checks, now=later) == 503  # expired
    aws2 = Aws()
    checks = real(aws2)
    receive(s, signed(bounce(eid="ev_3")), checks)
    receive(s, signed(bounce(eid="ev_4")), checks, now=NOW + timedelta(hours=25))
    assert len(aws2.calls) == 2


class SlowAws(Aws):
    """Answers for a ``junk`` file name only once ``leave`` is set."""

    def __init__(self):
        super().__init__()
        self.inside, self.leave, self.threads = threading.Semaphore(0), threading.Event(), []

    def __call__(self, host, path):
        if "junk" in path:
            self.inside.release()
            self.leave.wait(10)
        return super().__call__(host, path)

    def hold(self, check, tenant, count):
        """``count`` checks for ``tenant`` that wait for their certificate."""
        for i in range(count):
            args = ((tenant, REGION, "junk%d-%s.pem" % (i, tenant), NOW), b"", "")
            self.threads.append(threading.Thread(target=check, args=args))
            self.threads[-1].start()
            assert self.inside.acquire(timeout=10)

    def end(self):
        self.leave.set()
        for t in self.threads:
            t.join()


def test_a_company_that_fills_its_certificate_fetches_holds_back_no_other():
    aws = SlowAws()
    checks = real(aws)
    try:
        aws.hold(checks[SNS], OTHER, verifiers.FETCHES_EACH)
        with pytest.raises(VerificationUnavailable):
            checks[SNS]((OTHER, REGION, "one-more.pem", NOW), b"", "")
        s = wh_store(SNS)
        assert receive(s, signed(bounce()), checks) == 200 and active(s, "hard_bounce")
    finally:
        aws.end()
    assert checks[SNS]((OTHER, REGION, "one-more.pem", NOW), b"", "") is False  # its places are free again


def test_the_receiver_tells_the_check_which_company_the_endpoint_belongs_to():
    seen = []
    assert receive(wh_store(SNS), signed(bounce()), {SNS: lambda signer, *rest: seen.append(signer) or True}) == 200
    assert seen == [(T, REGION, "SimpleNotificationService-synthetic.pem", NOW)]


def test_all_companies_together_have_a_limit_and_a_kept_certificate_still_works_past_it():
    aws = SlowAws()
    checks, s = real(aws), wh_store(SNS)
    later = NOW + verifiers.KEEP + timedelta(minutes=1)
    assert receive(s, signed(bounce()), checks) == 200  # kept from now on, and due for a new fetch at ``later``
    fetched = len(aws.calls)
    try:
        for n in range(verifiers.FETCHES // verifiers.FETCHES_EACH):
            aws.hold(checks[SNS], "t_%d" % n, verifiers.FETCHES_EACH)
        with pytest.raises(VerificationUnavailable):
            checks[SNS]((T, REGION, "one-more.pem", NOW), b"", "")
        env = dict(bounce(eid="ev_2"), Timestamp=iso(later))
        assert receive(s, signed(env), checks, now=later) == 200 and len(aws.calls) == fetched
    finally:
        aws.end()


def test_a_fetch_that_fails_gives_its_place_back():
    aws = Aws()
    aws.fail, check = True, real(aws)[SNS]
    for n in range(verifiers.FETCHES + 1):
        with pytest.raises(VerificationUnavailable):
            check((T, REGION, "a.pem", NOW), b"", "")
    aws.fail = False
    assert check((T, REGION, "a.pem", NOW), b"", "") is False


def test_a_stored_topic_outside_the_standard_partition_cannot_be_checked():
    for topic in ("arn:aws-cn:sns:cn-north-1:000000000000:x", "arn:aws:sqs:me-south-1:000000000000:x", "", "x\n", None):
        with pytest.raises(VerificationUnavailable):
            sns.envelope(json.dumps(dict(bounce(), TopicArn=topic, Signature="")).encode(), topic, NOW)


# --- SNS: line breaks, age and replay --------------------------------------------------------------------------

@pytest.mark.parametrize("field", ["MessageId", "Timestamp"])
def test_a_line_break_in_a_signed_field_other_than_the_text_is_refused(field):
    """The signed text joins the fields with line breaks: one inside a field could move words between fields."""
    s, env = wh_store(SNS), bounce()
    env[field] += "\nx"
    assert receive(s, signed(env), real(Aws())) == 401 and not s.suppressions


@pytest.mark.parametrize("age,status", [(timedelta(hours=192, seconds=-300), 200), (timedelta(hours=192, seconds=-299), 401),
                                        (timedelta(seconds=-300), 200)])
def test_an_sns_message_older_than_the_replay_memory_is_refused(age, status):
    s = wh_store(SNS)
    assert receive(s, signed(dict(bounce(), Timestamp=iso(NOW - age))), real(Aws())) == status


def test_a_signed_sns_message_ahead_of_our_clock_is_503_with_an_alert_and_applied_once_the_clock_is_right():
    s, checks = wh_store(SNS), real(Aws())
    req = signed(dict(bounce(), Timestamp=iso(NOW + timedelta(seconds=301))))
    assert receive(s, req, checks) == 503 and not s.suppressions
    assert audit_codes(s) == ["verification_unavailable"] and s.audit[0]["alert"] is True
    assert receive(s, req, checks, now=NOW + timedelta(seconds=1)) == 200 and len(s.suppressions) == 1


@pytest.mark.parametrize("ahead", [timedelta(seconds=301), timedelta(days=400)])
def test_a_forged_sns_message_ahead_of_our_clock_is_refused(ahead):
    s, req = wh_store(SNS), signed(dict(bounce(), Timestamp=iso(NOW)))
    env = dict(json.loads(req["body"]), Timestamp=iso(NOW + ahead))
    assert receive(s, dict(req, body=json.dumps(env).encode()), real(Aws())) == 401 and audit_codes(s) == ["EML-001"]


@pytest.mark.parametrize("ahead", [0, 1, 300])
def test_a_captured_sns_message_never_applies_twice(ahead):
    """While its age is allowed the message id is still known, also when our clock was behind at the first delivery."""
    s, checks = wh_store(SNS), real(Aws())
    req = signed(dict(bounce(), Timestamp=iso(NOW + timedelta(seconds=ahead))))
    assert receive(s, req, checks) == 200 and audit_codes(s).count("applied") == 1
    answers = [receive(s, req, checks, now=NOW + timedelta(hours=192, seconds=n)) for n in range(-301, 302)]
    assert answers == sorted(answers) and set(answers) == {200, 401} and audit_codes(s).count("applied") == 1


# --- the SNS subscription step -----------------------------------------------------------------------------------

def confirmation(**kw):
    return dict({"Type": "SubscriptionConfirmation", "MessageId": "ev_sub", "TopicArn": TOPIC, "Token": TOKEN,
                 "Message": "You have chosen to subscribe to the topic", "Timestamp": iso(NOW), "SignatureVersion": "2",
                 "SubscribeURL": "https://evil.test/?Action=ConfirmSubscription", "SigningCertURL": CERT}, **kw)


def confirm_calls(aws):
    return [(host, parse_qs(urlsplit(path).query)) for host, path in aws.calls if path.startswith("/?")]


def test_an_expected_subscription_is_confirmed_at_amazons_own_address_not_the_one_in_the_message():
    s, aws = wh_store(SNS), Aws()
    checks = real(aws)
    sns.expect_subscription(s, T, "con_main", NOW - timedelta(minutes=5))
    assert receive(s, signed(confirmation()), checks) == 200
    assert confirm_calls(aws) == [("sns.me-south-1.amazonaws.com", {
        "Action": ["ConfirmSubscription"], "TopicArn": [TOPIC], "Token": [TOKEN], "Version": ["2010-03-31"]})]
    assert s.sns_subscriptions[(T, "con_main")] == {"state": "confirmed", "at": NOW, "messageId": "ev_sub",
                                                    "subscriptionArn": aws.arn}
    assert TOKEN not in str(s.audit) + str(s.sns_subscriptions) and audit_codes(s)[-1] == "sns_confirmed"
    assert receive(s, signed(confirmation()), checks) == 200  # Amazon repeats it when our answer was lost
    assert len(confirm_calls(aws)) == 1 and not any(a.get("alert") for a in s.audit)


@pytest.mark.parametrize("expected", [None, NOW - timedelta(hours=48, seconds=1), NOW + timedelta(seconds=1), "confirmed"])
def test_a_subscription_nobody_expects_is_never_confirmed(expected):
    s, aws = wh_store(SNS), Aws()
    if expected == "confirmed":
        s.sns_subscriptions[(T, "con_main")] = {"state": "confirmed", "at": NOW, "messageId": "ev_0", "subscriptionArn": "x"}
    elif expected:
        sns.expect_subscription(s, T, "con_main", expected)
    sns.expect_subscription(s, OTHER, "con_main", NOW)  # another company's step opens nothing here
    assert receive(s, signed(confirmation()), real(aws)) == 200
    assert confirm_calls(aws) == []
    assert s.audit[-1]["code"] == "sns_confirmation_not_expected" and s.audit[-1]["alert"] is True


@pytest.mark.parametrize("change", ["key", "topic", "Token", "SubscribeURL"])
def test_an_unverified_subscription_message_is_refused_and_confirms_nothing(change):
    s, aws = wh_store(SNS), Aws()
    sns.expect_subscription(s, T, "con_main", NOW)
    req = signed(confirmation(**({"TopicArn": TOPIC + "x"} if change == "topic" else {})),
                 **({"key": pki.rsa_key()} if change == "key" else {}))
    if change in ("Token", "SubscribeURL"):  # both are signed
        req["body"] = json.dumps(dict(json.loads(req["body"]), **{change: "https://evil.test/"})).encode()
    assert receive(s, req, real(aws)) == 401 and confirm_calls(aws) == []
    assert s.sns_subscriptions[(T, "con_main")]["state"] == "expected"


@pytest.mark.parametrize("fault", ["down", "other_topic"])
def test_a_confirmation_amazon_does_not_accept_is_tried_again(fault):
    s, aws = wh_store(SNS), Aws()
    checks = real(aws)
    receive(s, signed(bounce()), checks)  # the certificate is known
    sns.expect_subscription(s, T, "con_main", NOW)
    aws.fail, good, aws.arn = fault == "down", aws.arn, aws.arn if fault == "down" else TOPIC + "x:" + aws.arn[-36:]
    assert receive(s, signed(confirmation()), checks) == 503
    assert s.sns_subscriptions[(T, "con_main")]["state"] == "expected" and s.audit[-1]["alert"] is True
    aws.fail, aws.arn = False, good
    assert receive(s, signed(confirmation()), checks) == 200
    assert s.sns_subscriptions[(T, "con_main")]["state"] == "confirmed"


def test_the_end_of_the_subscription_raises_an_alarm_and_calls_nobody():
    s, aws = wh_store(SNS), Aws()
    assert receive(s, signed(confirmation(Type="UnsubscribeConfirmation")), real(aws)) == 200
    assert confirm_calls(aws) == [] and s.audit[-1]["code"] == "sns_subscription_ended" and s.audit[-1]["alert"] is True


# --- the fetch itself, against a TLS server on this machine ---------------------------------------------------------

@pytest.fixture
def server(tmp_path, monkeypatch):
    """A TLS server for ``localhost`` whose authority is the only one this process trusts."""
    key = pki.rsa_key()
    chain, root = tmp_path / "server.pem", tmp_path / "root.pem"
    chain.write_bytes(pki.key_pem(key) + pki.pem(ROOT.issue("localhost", key)))
    root.write_bytes(pki.pem(ROOT.cert))
    monkeypatch.setenv("SSL_CERT_FILE", str(root))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "none"))
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/moved":
                self.send_response(302)
                self.send_header("Location", "/good")
                self.end_headers()
                return
            size = {"/large": verifiers.MAX_ANSWER + 1, "/limit": verifiers.MAX_ANSWER}.get(self.path, 4)
            self.send_response(int(self.path[1:]) if self.path[1:].isdigit() else 200)
            if self.path != "/drip-without-length":
                self.send_header("Content-Length", str(size + (1 if self.path == "/short" else 0)))
            self.end_headers()
            try:
                if self.path.startswith("/drip"):
                    for _ in range(4):
                        time.sleep(0.4)
                        self.wfile.write(b"x")
                else:
                    self.wfile.write(b"x" * size)
            except OSError:
                pass

        def log_message(self, *args):
            pass
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(chain)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield "localhost:%d" % httpd.server_port, seen
    httpd.shutdown()
    httpd.server_close()


def unavailable(host, path):
    with pytest.raises(VerificationUnavailable):
        verifiers.https_get(host, path)
    return True


def test_the_fetch_reads_a_small_answer(server):
    assert verifiers.https_get(server[0], "/good") == b"xxxx"
    assert len(verifiers.https_get(server[0], "/limit")) == verifiers.MAX_ANSWER


def test_the_fetch_follows_no_redirect(server):
    assert unavailable(server[0], "/moved") and server[1] == ["/moved"]


@pytest.mark.parametrize("path", ["/large", "/short", "/404", "/500", "/204"])
def test_the_fetch_refuses_a_large_short_or_failed_answer(server, path):
    assert unavailable(server[0], path)


@pytest.mark.parametrize("path", ["/drip", "/drip-without-length"])  # without a length, a cut answer looks complete
def test_the_fetch_stops_a_slow_answer(server, monkeypatch, path):
    monkeypatch.setattr(verifiers, "TOTAL_SECONDS", 0.6)
    start = time.monotonic()
    assert unavailable(server[0], path) and time.monotonic() - start < 1.4
    time.sleep(0.2)
    assert not [t for t in threading.enumerate() if "(_fetch)" in t.name]  # cut off, not left to run on


def test_an_answer_after_the_time_limit_is_refused_also_when_the_cut_looks_like_its_end(server, monkeypatch):
    """Whether a cut connection reads as an error or as the end differs by system, so the clock is asked as well."""
    monkeypatch.setattr(verifiers, "TOTAL_SECONDS", 0.6)
    monkeypatch.setattr(verifiers.threading.Thread, "join", lambda thread, wait: time.sleep(2))
    assert unavailable(server[0], "/drip-without-length")


def test_the_time_limit_holds_for_the_name_lookup_too(server, monkeypatch):
    monkeypatch.setattr(verifiers, "TOTAL_SECONDS", 0.6)
    lookup, start = socket.getaddrinfo, time.monotonic()
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (time.sleep(1.2), lookup(*a, **k))[1])
    assert unavailable(server[0], "/good") and time.monotonic() - start < 1.1
    time.sleep(1)
    assert server[1] == []  # the late connection asks for nothing


def test_the_time_limit_holds_for_the_tls_handshake_too(monkeypatch):
    monkeypatch.setattr(verifiers, "TOTAL_SECONDS", 0.6)
    with socket.create_server(("127.0.0.1", 0)) as silent:  # it accepts the connection and never answers
        start = time.monotonic()
        assert unavailable("127.0.0.1:%d" % silent.getsockname()[1], "/good") and time.monotonic() - start < 1.1


def test_the_fetch_trusts_only_a_certificate_of_the_named_host(server, monkeypatch, tmp_path):
    assert unavailable(server[0].replace("localhost", "127.0.0.1"), "/good")  # a certificate for another name
    other = tmp_path / "other.pem"
    other.write_bytes(pki.pem(STRANGER.cert))
    monkeypatch.setenv("SSL_CERT_FILE", str(other))
    assert unavailable(server[0], "/good") and server[1] == []


def test_a_fetch_that_cannot_start_its_clock_is_unavailable(server, monkeypatch):
    monkeypatch.setattr(verifiers.threading.Thread, "start", mock.Mock(side_effect=RuntimeError("can't start new thread")))
    assert unavailable(server[0], "/good") and server[1] == []


def test_the_fetch_reports_a_closed_port_as_unavailable():
    assert unavailable("localhost:9", "/good")


# --- a planned change of the webhook secret (secrets-management S13: the old one for at most 24 hours) ------------------

@pytest.mark.parametrize("hours,status", [(0, 200), (23, 200), (24, 401), (-1, 401)])
def test_the_replaced_sendgrid_key_is_accepted_for_24_hours_only(hours, status):
    old, new = pki.ec_key(), pki.ec_key()
    s = sendgrid_store(new)
    s.webhook_secrets[(T, "con_main")]["previous"] = {"publicKey": pki.public_key_text(old),
                                                      "replacedAt": iso(NOW - timedelta(hours=hours))}
    assert receive(s, sendgrid(old), real(Aws())) == status
    assert receive(s, sendgrid(new, eid="ev_2"), real(Aws())) == 200


def test_the_replaced_secret_works_for_each_scheme_and_a_broken_record_of_it_opens_nothing():
    for scheme in ("basic_auth_ip_allowlist", "hmac_sha256_timestamp_token", SNS):
        s = wh_store(scheme)
        key, old = (T, "con_main"), dict(s.webhook_secrets[(T, "con_main")])
        new = {"topicArn": TOPIC + "-new", "user": "hook", "password": "synthetic-next", "signingKey": b"synthetic-next"}
        checks = real(Aws())
        req = signed(bounce()) if scheme == SNS else request(scheme, "bounced")
        for broken in (None, "x", {}, dict(old), dict(old, replacedAt="yesterday"), dict(old, replacedAt=None)):
            s.webhook_secrets[key] = dict(new, previous=broken)
            assert receive(s, req, checks) == 401
        s.webhook_secrets[key] = dict(new, previous=dict(old, replacedAt=iso(NOW)))
        assert receive(s, req, checks) == 200 and active(s, "hard_bounce")


def test_the_helper_signs_what_the_older_tests_sign():
    env = bounce()
    assert sns.envelope(json.dumps(env).encode(), TOPIC, NOW)[2] == sns_string(env)
