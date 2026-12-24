"""ERP-025 slice 8d, open path 1: stored invoice copies made before slice 8b leave the email record.

With ``store_attached_pdf_document`` on, the engine kept each mailed print as a private File on the email record
(Communication; frappe ``email_queue.py`` ``_store_file``, lines 477-499), which its sender, Inbox Users and
System Managers who read the invoice may open, and made it as the mail job (Administrator) before slice 8b.
Since slice 8b the copy sits on its queue row. This patch moves the older copies there too:

- a copy tied to its queue row (the row of that email record whose Sales Invoice print gives the copy's name,
  ``attach_print``'s ``<name>.pdf`` or ``.html``, with the engine's six-character suffix for a repeated name) is
  moved to that row: readable by System Managers and the File's owner;
- a copy of the record's own invoice that no row ties any more (old rows are cleared) is detached: readable only
  by Administrator and the File's owner. It is never attached to the invoice, whose readers may lack the card
  rights the copy was made with.

Writes the two fields only (no save, no modified date). A second run finds nothing more. Returns the counts.
"""

from __future__ import annotations

import json
import re

import frappe

INVOICE = "Sales Invoice"


def _base(name) -> str:
    """``frappe.attach_print``'s file name: spaces dropped, slashes turned into dashes."""
    return str(name or "").replace(" ", "").replace("/", "-")


def _is_copy(file_name, names) -> bool:
    return any(re.fullmatch(rf"{re.escape(_base(name))}(?:[0-9a-f]{{6}})?\.(?:pdf|html)", file_name or "")
               for name in names if name)


def _printed(attachments) -> list:
    try:
        items = json.loads(attachments or "[]")
    except ValueError:
        return []
    return [att.get("file_name") or att.get("name") for att in items if isinstance(att, dict)
            and att.get("print_format_attachment") == 1 and att.get("doctype") == INVOICE]


def move_stored_invoice_copies() -> dict[str, int]:
    counts = {"moved": 0, "detached": 0}
    files = frappe.get_all("File", filters={"attached_to_doctype": "Communication", "is_private": 1},
                           fields=["name", "file_name", "attached_to_name"])
    for file in files:
        rows = frappe.get_all("Email Queue", filters={"communication": file.attached_to_name},
                              fields=["name", "attachments"], order_by="creation asc")
        row = next((r.name for r in rows if _is_copy(file.file_name, _printed(r.attachments))), None)
        if row:
            frappe.db.set_value("File", file.name, {"attached_to_doctype": "Email Queue", "attached_to_name": row},
                                update_modified=False)
            counts["moved"] += 1
            continue
        record = frappe.db.get_value("Communication", file.attached_to_name,
                                     ["reference_doctype", "reference_name"], as_dict=True)
        if record and record.reference_doctype == INVOICE and _is_copy(file.file_name, [record.reference_name]):
            frappe.db.set_value("File", file.name, {"attached_to_doctype": None, "attached_to_name": None,
                                                    "attached_to_field": None}, update_modified=False)
            counts["detached"] += 1
    return counts


def execute():
    counts = move_stored_invoice_copies()
    print(f"ERP-025: stored invoice copies moved to their queue row: {counts['moved']}, "
          f"detached: {counts['detached']}")
