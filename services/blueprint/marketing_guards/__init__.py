"""Marketing guards (BPL-090): who sees a segment and its people, who may approve a campaign, and what may be sent.
How to call them, and in which order: README.md."""
from .guards import Campaign, MarketingGuards, Principal, Record
from .refusals import MarketingRefused

__all__ = ["Campaign", "MarketingGuards", "MarketingRefused", "Principal", "Record"]
