"""The gateway side of the public pages port (WEB-061): the store behind pay, unsubscribe, accept and storefront links.

Wire rules: web/public/README.md, "Gateway wire rules". No HTTP server, no signature check and no live route here.
"""
from .store import PostgresLinkStore, PublicLinksUnavailable

__all__ = ["PostgresLinkStore", "PublicLinksUnavailable"]
