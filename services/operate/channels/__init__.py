"""Channel port for the chat (OPR-015): push first, WhatsApp opt-in behind a flag. Design: docs/product/opr-015-messaging-channel.md.

Test doubles live in services/operate/tests/channels/fakes.py, outside this package."""
from .errors import TABLE, ChannelFailure, render
from .models import (CHANNELS, KINDS, LOCALES, PURPOSE, Binding, Consent, Delivery, Notification, Outbound,
                     SendResult)
from .ports import (AuditAlert, AuditSink, BindingStore, BudgetStore, ChannelAdapter, ClaimStore, ConsentStore,
                    SendGuards, TenantSettings)
from .service import ChannelConfig, ChannelService
from .templates import load_catalog, lint_text, render_template
