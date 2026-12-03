"""Plain-language text for the host layer (OPR-022, review item 5). Refusal codes stay internal: the host shows
`user_message(code)`, never the code. Every code in `errors.CODES` has a sentence that names the field and the fix."""
from __future__ import annotations

_MESSAGES = {
    "not_admin": "Only a workspace owner or admin who confirmed their sign-in just now can open the memory list.",
    "not_owner": "You can only confirm a memory that belongs to you. Sign in as its owner and try again.",
    "reveal_limit": "You have opened the maximum number of memory entries for this hour. Wait an hour or ask another admin.",
    "invalid_scope": "The workspace or user in this request is not valid. Reload the page and try again.",
    "invalid_input": "One of the fields is empty, too long or not in the expected form. Check the reason and the entry, then try again.",
    "kind_not_allowed": "That kind of memory is not allowed. Choose preference, fact or another listed kind.",
    "too_large": "The memory text is too long. Shorten it and save again.",
    "empty_after_redaction": "Nothing was left to save after personal details were removed. Write the memory without names, numbers or addresses.",
    "quota_exceeded": "The memory list is full. Delete or confirm some entries, then save again.",
    "clock_invalid": "The system clock could not be read, so nothing was saved. Try again in a minute.",
    "not_found": "That memory entry does not exist or has expired. Refresh the list.",
    "audit_failed": "The action could not be recorded, so it was not done. Try again in a minute.",
    "store_failed": "The memory store did not answer, so nothing was changed. Try again in a minute.",
    "not_unverified": "That entry is already confirmed. Refresh the list.",
    "secret_detected": "The text looks like a password or key, so it was not saved. Remove it and save again.",
}
_FALLBACK = "Something went wrong and nothing was changed. Try again, or contact support."


def user_message(code: str) -> str:
    return _MESSAGES.get(code, _FALLBACK)
