#!/usr/bin/env python3
"""Optional read-only IMAP bridge for a dedicated display inbox.

Only matching subject lines are shown. No mailbox changes, HTML, links,
attachments or bodies are downloaded. Nothing is executed.
"""
import argparse
import imaplib
import logging
import os
import re
import ssl
import time
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesHeaderParser
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from clock import ROOT, read_json, safe_text, write_json_atomic

LOG = logging.getLogger("corvus-mail")
PREFIX = "CORVUS:"
DEFAULT_SENDER = "sender@example.com"
MAX_AGE = 24 * 60 * 60
MONTHS = ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec")


def extract_notice(raw: bytes, sender: str, now: float):
    """Return a bounded, recent subject from the expected From address."""
    try:
        msg = BytesHeaderParser(policy=policy.default).parsebytes(raw)
        if len(msg.get_all("From", [])) != 1 or len(msg.get_all("Subject", [])) != 1:
            return None
        actual = parseaddr(str(msg.get("From", "")))[1].casefold()
        subject = str(msg.get("Subject", ""))
        if actual != sender.casefold() or not subject.startswith(PREFIX):
            return None
        stamp = parsedate_to_datetime(str(msg["Date"]))
        if stamp is None or stamp.tzinfo is None:
            return None
        timestamp = stamp.timestamp()
        if not now - MAX_AGE < timestamp <= now + 300:
            return None
        text = safe_text(subject[len(PREFIX):], 240)
        if not text:
            return None
        return {"text": text, "received_at":timestamp, "expires_at":timestamp+MAX_AGE}
    except (TypeError, ValueError, OverflowError, IndexError):
        return None


def checked(result):
    status, data = result
    if status != "OK":
        raise RuntimeError("IMAP operation did not succeed")
    return data


def quote(value: str):
    if any(c in value for c in ('\r','\n','"','\\')):
        raise ValueError("Invalid IMAP search argument")
    return '"' + value + '"'


def find_notice(client, sender, now):
    checked(client.select("INBOX", readonly=True))
    # IMAP SINCE uses dates, not timestamps. Search yesterday to cover offsets;
    # extract_notice enforces the stricter 24-hour message date afterwards.
    since = datetime.fromtimestamp(now,timezone.utc) - timedelta(days=1)
    day = f"{since.day:02}-{MONTHS[since.month-1]}-{since.year}"
    data = checked(client.uid("SEARCH",None,"SINCE",day,"FROM",quote(sender),"SUBJECT",quote(PREFIX)))
    ids = [int(v) for v in (data[0] or b"").split() if v.isdigit()]
    candidates = []
    for uid in sorted(set(ids),reverse=True)[:30]:
        response = checked(client.uid("FETCH",str(uid),"(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])"))
        for entry in response:
            if isinstance(entry,tuple) and isinstance(entry[1],bytes) and len(entry[1]) < 32768:
                note = extract_notice(entry[1],sender,now)
                if note:
                    candidates.append(note)
    return max(candidates,key=lambda n:n["received_at"],default=None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"notice.json")
    args = parser.parse_args(argv)
    host = os.environ.get("CORVUS_IMAP_HOST")
    user = os.environ.get("CORVUS_IMAP_USER")
    password = os.environ.get("CORVUS_IMAP_PASSWORD")
    sender = os.environ.get("CORVUS_IMAP_SENDER", "")
    if not host or not user or not password:
        parser.error("Set CORVUS_IMAP_HOST, CORVUS_IMAP_USER and CORVUS_IMAP_PASSWORD yourself.")
    if not re.fullmatch(r"[^\s@\"\\]+@[^\s@\"\\]+",sender):
        parser.error("CORVUS_IMAP_SENDER must be one email address")
    now = time.time()
    try:
        with imaplib.IMAP4_SSL(host,port=993,ssl_context=ssl.create_default_context(),timeout=10) as client:
            checked(client.login(user,password))
            note = find_notice(client,sender,now)
        if note is None:
            LOG.info("No recent matching notice; keeping any existing unexpired note")
            return 0
        try:
            existing = read_json(args.out)
            if float(existing.get("received_at",0)) > note["received_at"]:
                LOG.info("A newer notice is already present")
                return 0
        except (OSError,ValueError,TypeError):
            pass
        write_json_atomic(args.out,note)
        LOG.info("Updated local notice file (not printing private notice text)")
        return 0
    except (OSError,RuntimeError,ValueError,imaplib.IMAP4.error) as exc:
        LOG.error("No change to notice: %s",type(exc).__name__)
        return 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,format="%(levelname)s: %(message)s")
    raise SystemExit(main())
