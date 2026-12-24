# published_vectors.json

Test data only: signed samples that the providers publish in the tests of their own libraries, read on 2026-12-24. Public keys, one public certificate and signatures; no private key and no credential.

| Entry | Source | Commit | Licence | Left out or changed |
|---|---|---|---|---|
| `sns` | `aws/aws-sdk-java-v2`, `services-custom/sns-message-manager/src/test/resources/software/amazon/awssdk/messagemanager/sns/internal/`: `test-notification-signature-v2.json` and `SimpleNotificationService-7506a1e35b36ef5a444dd1a8e7cc3ed8.pem` | `81c67eb36ec782080fc5f14b5fc0bb516b0ea20b` | Apache-2.0 | `UnsubscribeURL` (not signed); the certificate is stored as a list of lines |
| `sendgrid` | `sendgrid/sendgrid-python`, `test/unit/test_eventwebhook.py` | `1dcc378bb90ed0d043c9dcfd239eb4c0b5501a81` | MIT | Nothing. The payload names the sample address of that test; it is inside the signature, so it cannot be replaced |

`services-custom/sns-message-manager/` of the same commit is also the source of the names on the Amazon signing certificates (`SnsHostProvider.java`).
