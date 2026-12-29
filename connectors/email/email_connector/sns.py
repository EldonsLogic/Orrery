"""Amazon SNS envelopes: what is signed, how old it may be, and the subscription step (DSC-026, contract section 5).

Signed fields and their order: docs.aws.amazon.com/sns/latest/dg/
sns-verify-signature-of-message-verify-message-signature.html (2026-12-24). A line break is refused in every signed
field but the text and the subject, as Amazon's own validators do: the signed text joins fields with line breaks.
"""

import hmac
import json
import re
from datetime import timedelta

from .errors import Unverified, VerificationUnavailable
from .suppression import when

NOTIFICATION = ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type")
SUBSCRIPTION = ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type")
SIGNED = {"Notification": NOTIFICATION, "SubscriptionConfirmation": SUBSCRIPTION, "UnsubscribeConfirmation": SUBSCRIPTION}
TOPIC = re.compile(r"arn:aws:sns:([a-z]{2}(?:-[a-z]+)+-[0-9]{1,2}):[0-9]{12}:[A-Za-z0-9_-]{1,256}")
CERTIFICATE = re.compile(r"https://sns\.([a-z0-9-]{3,40})\.amazonaws\.com/([A-Za-z0-9_-]{1,200}\.pem)")
AHEAD = timedelta(seconds=300)
EXPECTED_FOR = timedelta(hours=48)  # Amazon's confirmation token lives two days (API_Subscribe.html, 2026-12-24)


def envelope(body, topic_arn, now):
    """(fields, signer, signed bytes) of a message for the pinned topic, not yet verified; else Unverified.

    ``signer`` holds no address from the message: the region is the pinned topic's, only the file name is read.
    """
    topic = TOPIC.fullmatch(topic_arn) if isinstance(topic_arn, str) else None
    if topic is None:
        raise VerificationUnavailable("stored topic")
    env = json.loads(body)
    names = [n for n in SIGNED.get(env["Type"], ()) if n != "Subject" or n in env]
    if not names or not all(isinstance(env.get(n), str) for n in names):
        raise Unverified()
    if any(c in env[n] for n in names if n not in ("Message", "Subject") for c in "\r\n"):
        raise Unverified()
    certificate = CERTIFICATE.fullmatch(env["SigningCertURL"])
    if (env["SignatureVersion"] != "2" or certificate is None or certificate[1] != topic[1]
            or not hmac.compare_digest(env["TopicArn"].encode(), topic_arn.encode())):
        raise Unverified()
    return env, (topic[1], certificate[2], now), "".join("%s\n%s\n" % (n, env[n]) for n in names).encode()


def check_time(env, now, keep_hours):
    """The signed time of a message whose signature is right.

    More than ``AHEAD`` in the future: Amazon signed it, so our own clock runs behind. That is no refusal: it is
    answered 503 with an alert, and Amazon sends it again. The replay memory holds a message id for ``keep_hours``
    from its first delivery, when the signed time could be ``AHEAD`` of our clock: an older message than that allows
    is refused, as its id may be forgotten. Amazon retries for an hour at most (sns-message-delivery-retries.html,
    2026-12-24).
    """
    age = now - when(env["Timestamp"])
    if age < -AHEAD:
        raise VerificationUnavailable("our clock is behind")
    if age > timedelta(hours=keep_hours) - AHEAD:
        raise Unverified()


def expect_subscription(store, tenant, connection, now):
    """Let the next SubscriptionConfirmation of this connection's topic be confirmed, for two days.

    For the approved connect step only, before the endpoint is subscribed at Amazon.
    """
    store.put("sns_subscriptions", (tenant, connection), {"state": "expected", "at": now})


def subscription_message(store, tenant, connection, env, confirm, now):
    """Act on a verified message that is not a Notification. Returns (audit code or None, alert)."""
    if env["Type"] != "SubscriptionConfirmation":
        return "sns_subscription_ended", True  # no more bounces or complaints arrive until someone subscribes again
    row = store.get("sns_subscriptions", (tenant, connection)) or {}
    if row.get("state") == "confirmed" and row["messageId"] == env["MessageId"]:
        return None, False  # Amazon repeats the message when our answer was lost
    if row.get("state") != "expected" or not timedelta(0) <= now - row["at"] <= EXPECTED_FOR:
        return "sns_confirmation_not_expected", True
    if confirm is None:
        raise VerificationUnavailable("no way to confirm")
    arn = confirm(TOPIC.fullmatch(env["TopicArn"])[1], env["TopicArn"], env["Token"])  # never env["SubscribeURL"]
    store.put("sns_subscriptions", (tenant, connection),
              {"state": "confirmed", "at": now, "messageId": env["MessageId"], "subscriptionArn": arn})
    return "sns_confirmed", False
