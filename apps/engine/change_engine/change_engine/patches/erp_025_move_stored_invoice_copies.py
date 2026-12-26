"""ERP-025 slice 8d, open path 1: stored invoice copies made before slice 8b leave the email record.

With ``store_attached_pdf_document`` on, the engine kept each mailed print as a private File on the email record
(Communication; frappe ``email_queue.py`` ``_store_file``, lines 477-499), which its sender, Inbox Users and
System Managers who read the invoice may open, and made it as the mail job (Administrator) before slice 8b.
Since slice 8b the copy sits on its queue row. This patch moves the older copies there too.

Only a File on an email record we sent is touched (review of #1041, M2): ``sent_or_received`` "Sent" (a
customer's reply is stored "Received", ``receive.py`` lines 620-640, and keeps its files), and the File is tied
to no field. Nothing marks the engine's copy: it is made as whoever runs the send (the sender, the mail job, or
any System Manager who presses "Send Now" on the row, ``email_queue.py`` lines 520-525), and a repeated name gets
the last six characters of the content hash, as any upload does (``file.py`` lines 933-937).

- a File tied to a queue row (the row of that email record whose Sales Invoice print gives the File's name,
  ``attach_print``'s ``<name>.pdf`` or ``.html``, with or without that six-character suffix) is moved to that row:
  readable by System Managers and the File's owner, unless that row sent the File itself as an attachment (a
  person's own file of that name). A file a colleague attached by hand under that name is moved too (the output
  names it);
- a copy of the record's own invoice that no row ties any more (old rows are cleared) and that the mail job made
  (owner Administrator) is detached: readable only by Administrator and the File's owner. It is never attached
  to the invoice, whose readers may lack the card rights the copy was made with. A file Administrator attached by
  hand under that name is detached too (no mark tells it apart; the output names it);
- any other File named like the record's invoice is left where it is, and named in the output.

Writes the two fields only (no save, no modified date). A second run finds nothing more. Prints each File
(its id, never its name or content) with the record it was on and, if moved, the row, so a person can put it
back. One query for the files, two per 500 email records.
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


def _items(attachments) -> list:
    try:
        items = json.loads(attachments or "[]")
    except ValueError:
        return []
    return [att for att in items if isinstance(att, dict)]


def _printed(attachments) -> list:
    return [att.get("file_name") or att.get("name") for att in _items(attachments)
            if att.get("print_format_attachment") == 1 and att.get("doctype") == INVOICE]


def _sent_as_file(file, rows) -> bool:
    """The mail's own attachment (``{"fid": <File>}``, ``mixins.py`` line 220): there before the send, so not the
    stored copy, which the engine skipped making when a File of that name was already there (``_store_file``)."""
    return any(att.get("fid") == file for row in rows for att in _items(row.attachments))


def _by_name(doctype, field, names, fields, order_by=None) -> list:
    rows = []
    for i in range(0, len(names), 500):
        rows += frappe.get_all(doctype, filters={field: ["in", names[i:i + 500]]}, fields=fields, order_by=order_by)
    return rows


def move_stored_invoice_copies() -> dict[str, list]:
    done = {"moved": [], "detached": [], "left": []}
    files = frappe.get_all("File", filters={"attached_to_doctype": "Communication", "is_private": 1},
                           fields=["name", "file_name", "owner", "attached_to_name", "attached_to_field"])
    names = sorted({file.attached_to_name for file in files if file.attached_to_name})
    records = {c.name: c for c in _by_name("Communication", "name", names,
                                           ["name", "sent_or_received", "reference_doctype", "reference_name"])}
    rows = {}
    for row in _by_name("Email Queue", "communication", names, ["name", "communication", "attachments"],
                        order_by="creation asc"):
        rows.setdefault(row.communication, []).append(row)
    for file in files:
        record = records.get(file.attached_to_name)
        if not record:
            continue
        own = record.reference_doctype == INVOICE and _is_copy(file.file_name, [record.reference_name])
        if record.sent_or_received != "Sent" or file.attached_to_field:
            if own:  # looks like a copy, but nothing proves it is ours
                done["left"].append((file.name, record.name))
            continue
        tied = rows.get(record.name, [])
        row = next((r.name for r in tied if _is_copy(file.file_name, _printed(r.attachments))), None)
        if row and _sent_as_file(file.name, tied):
            done["left"].append((file.name, record.name))
        elif row:
            frappe.db.set_value("File", file.name, {"attached_to_doctype": "Email Queue", "attached_to_name": row},
                                update_modified=False)
            done["moved"].append((file.name, record.name, row))
        elif own and file.owner == "Administrator":
            frappe.db.set_value("File", file.name, {"attached_to_doctype": None, "attached_to_name": None},
                                update_modified=False)
            done["detached"].append((file.name, record.name))
        elif own:
            done["left"].append((file.name, record.name))
    return done


def execute():
    done = move_stored_invoice_copies()
    for file, record, row in done["moved"]:
        print(f"ERP-025: File {file} moved from Communication {record} to Email Queue {row}")
    for file, record in done["detached"]:
        print(f"ERP-025: File {file} detached from Communication {record}")
    for file, record in done["left"]:
        print(f"ERP-025: File {file} left on Communication {record} (not provably our copy)")
    print(f"ERP-025: stored invoice copies moved: {len(done['moved'])}, detached: {len(done['detached'])}, "
          f"left: {len(done['left'])}")
