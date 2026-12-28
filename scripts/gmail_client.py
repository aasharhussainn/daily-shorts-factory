"""Gmail SMTP sender (with <18MB auto-compressed MP4 attachment) & IMAP reply listener."""

from __future__ import annotations

import email
import imaplib
import re
import smtplib
import subprocess
from email.header import decode_header
from email.message import EmailMessage
from email.utils import make_msgid, parsedate_to_datetime
from pathlib import Path
from typing import Any

from scripts.core.config import env_str

MAX_ATTACHMENT_MB = 17.5
BOT_HEADER_NAME = "X-Daily-Reel-Bot"


def _gmail_creds() -> tuple[str, str, str]:
    user = env_str("GMAIL_USER")
    app_pw = env_str("GMAIL_APP_PASSWORD").replace(" ", "")
    recipient = env_str("APPROVAL_RECIPIENT_EMAIL", user)
    if not (user and app_pw):
        raise RuntimeError(
            "Missing GMAIL_USER or GMAIL_APP_PASSWORD. Create a Google App Password and add it to GitHub Secrets."
        )
    return user, app_pw, recipient


def compress_for_email_if_needed(video_path: Path) -> Path:
    """Keep email attachment strictly under 18 MB so Gmail never rejects it."""
    size_mb = video_path.stat().st_size / (1024 * 1024)
    if size_mb <= MAX_ATTACHMENT_MB:
        return video_path

    compressed = video_path.with_name(f"{video_path.stem}_email_preview.mp4")
    print(
        f"[gmail] Video is {size_mb:.1f} MB (> {MAX_ATTACHMENT_MB} MB); "
        f"compressing preview copy for email attachment..."
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vf",
        "scale=720:1280",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "28",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(compressed),
    ]
    subprocess.run(cmd, check=True)
    return compressed


def send_email(
    subject: str,
    body_text: str,
    attachment_path: Path | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> str:
    """Send an email via Gmail SMTP SSL and return its Message-ID."""
    user, app_pw, recipient = _gmail_creds()
    msg = EmailMessage()
    msg_id = make_msgid(domain="daily-shorts-factory.local")
    msg["Message-ID"] = msg_id
    msg["From"] = f"Daily Shorts Factory <{user}>"
    msg["To"] = recipient
    msg["Subject"] = subject
    msg[BOT_HEADER_NAME] = "1"
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = references or in_reply_to

    msg.set_content(body_text)

    if attachment_path and attachment_path.exists():
        attach_file = compress_for_email_if_needed(attachment_path)
        size_mb = attach_file.stat().st_size / (1024 * 1024)
        if size_mb <= 23.0:
            msg.add_attachment(
                attach_file.read_bytes(),
                maintype="video",
                subtype="mp4",
                filename=attachment_path.name,
            )
        else:
            print(f"[gmail] Warning: compressed preview still {size_mb:.1f} MB; skipping attachment (Drive link included).")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=45) as smtp:
        smtp.login(user, app_pw)
        smtp.send_message(msg)

    print(f"[gmail] Sent email '{subject}' (Message-ID={msg_id})")
    return msg_id


def _decode_mime_header(value: str) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded = []
    for text, charset in parts:
        if isinstance(text, bytes):
            decoded.append(text.decode(charset or "utf-8", errors="ignore"))
        else:
            decoded.append(str(text))
    return "".join(decoded)


def _extract_plain_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(
                part.get("Content-Disposition", "")
            ).lower():
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="ignore")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="ignore")
    return ""


def _strip_quoted_reply(text: str) -> str:
    """Keep only the user's new reply text above Gmail's 'On ... wrote:' quote."""
    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith(">"):
            break
        if re.match(r"^On .+ wrote:$", line):
            break
        if line.startswith("-----Original Message-----"):
            break
        lines.append(raw_line)
    return "\n".join(lines).strip()


def parse_reply_command(reply_text: str) -> dict[str, str] | None:
    """Parse APPROVE, APPROVE NOW, or EDIT: <feedback> from top of reply text."""
    clean = _strip_quoted_reply(reply_text)
    if not clean:
        return None
    first_nonempty = next((ln.strip() for ln in clean.splitlines() if ln.strip()), "")
    upper = first_nonempty.upper()

    if re.match(r"^APPROVE\s+NOW\b", upper):
        return {"command": "APPROVE_NOW", "feedback": ""}
    if re.match(r"^APPROVE\b", upper):
        return {"command": "APPROVE", "feedback": ""}
    m_edit = re.match(r"^EDIT\s*:\s*(.+)$", clean, flags=re.IGNORECASE | re.DOTALL)
    if m_edit:
        return {"command": "EDIT", "feedback": m_edit.group(1).strip()}
    return None


def find_reply_for_job(job: dict[str, Any]) -> dict[str, Any] | None:
    """Check Gmail inbox via IMAP for a human reply to a pending job's exact email thread."""
    user, app_pw, _ = _gmail_creds()
    tracked_msg_ids = {
        mid.strip()
        for mid in (job.get("email_message_id"), job.get("latest_bot_message_id"))
        if mid and mid.strip()
    }
    expected_subj = re.sub(r"^(?:re:\s*)+", "", (job.get("email_subject") or "").strip(), flags=re.IGNORECASE).lower()
    date_tag = f"[Daily Reel {job.get('date', '')}]"
    processed_ids = set(job.get("processed_reply_message_ids") or [])

    with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
        imap.login(user, app_pw)
        imap.select("INBOX")

        # Search by date tag in Subject (fast & reliable across Gmail clients)
        status, data = imap.search(None, f'(SUBJECT "{date_tag}")')
        if status != "OK" or not data or not data[0]:
            return None

        msg_nums = data[0].split()
        # Check newest messages first
        for num in reversed(msg_nums[-25:]):
            st, msg_data = imap.fetch(num, "(RFC822)")
            if st != "OK" or not msg_data or not msg_data[0]:
                continue
            raw_bytes = msg_data[0][1]
            if not isinstance(raw_bytes, bytes):
                continue
            parsed = email.message_from_bytes(raw_bytes)

            # Skip our own bot emails
            if parsed.get(BOT_HEADER_NAME):
                continue

            reply_msg_id = (parsed.get("Message-ID") or "").strip()
            if reply_msg_id and reply_msg_id in processed_ids:
                continue

            # Strict thread match: if In-Reply-To/References headers exist, require
            # matching this job's exact Message-ID; otherwise fall back to exact full subject
            in_reply_to = (parsed.get("In-Reply-To") or "").strip()
            references = (parsed.get("References") or "").strip()
            subject = _decode_mime_header(parsed.get("Subject", ""))
            norm_subj = re.sub(r"^(?:re:\s*)+", "", subject.strip(), flags=re.IGNORECASE).lower()

            if in_reply_to or references:
                thread_matches = any(
                    mid in in_reply_to or mid in references for mid in tracked_msg_ids
                )
            elif expected_subj:
                thread_matches = norm_subj == expected_subj
            else:
                thread_matches = date_tag.lower() in norm_subj

            if not thread_matches:
                continue

            body = _extract_plain_body(parsed)
            cmd = parse_reply_command(body)
            if cmd:
                date_hdr = parsed.get("Date", "")
                try:
                    dt_iso = parsedate_to_datetime(date_hdr).isoformat()
                except Exception:
                    dt_iso = ""
                return {
                    **cmd,
                    "reply_message_id": reply_msg_id,
                    "reply_subject": subject,
                    "reply_date": dt_iso,
                }
    return None
