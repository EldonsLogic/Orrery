"""Channel port for the chat (OPR-015): push first, WhatsApp opt-in behind a flag. Design: docs/product/opr-015-messaging-channel.md."""
from .errors import ARABIC_REVIEW, TABLE, ChannelFailure, render
from .fake import FakeAdapter, MemoryBindingStore, MemoryConsentStore, MemoryTenantSettings
from .models import (CHANNELS, KINDS, LOCALES, PURPOSE, Binding, Consent, Delivery, Notification, Outbound,
                     SendResult)
from .ports import BindingStore, ChannelAdapter, ConsentStore, TenantSettings
from .service import ChannelConfig, ChannelService
from .templates import TEMPLATES, lint_text, render_template
