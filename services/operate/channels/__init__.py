"""Channel port for the chat (OPR-015): push first, WhatsApp opt-in behind a flag. Design: docs/product/opr-015-messaging-channel.md.

Test doubles live in services/operate/tests/channels/fakes.py, outside this package."""
from .errors import PERSON, TABLE, ChannelFailure, NotSent, PersonRefused, render
from .inbox import Inbox
from .models import (CHANNELS, KINDS, LOCALES, PURPOSE, Binding, Consent, Delivery, InboxItem, Notification, Offer,
                     Outbound, Person, SendResult)
from .people import IdentityPeople
from .phone import AddressVault, PhoneOptIn
from .ports import (AuditAlert, AuditSink, BindingStore, BudgetStore, ChannelAdapter, ClaimStore, ConsentStore,
                    InboxStore, OptInStore, People, SecretBox, SendGuards, TenantSettings)
from .postgres import ChannelDatabase, ChannelStores, StoreUnavailable, postgres_stores
from .service import ChannelConfig, ChannelService
from .templates import CONSENT_VERSIONS, consent_text, load_catalog, lint_text, render_template
