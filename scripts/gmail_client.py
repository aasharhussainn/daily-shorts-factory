"""Gmail SMTP sender (MP4 + cover.jpg attachments) & IMAP reply listener for Batch & Single jobs."""

from __future__ import annotations

import email
import imaplib
import mimetypes
import re
import smtplib
import subprocess
import time
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.message import EmailMessage
from email.utils import make_msgid, parsedate_to_datetime
from pathlib import Path
from typing import Any

from scripts.core.config import env_str

MAX_ATTACHMENT_MB = 17.5
MAX_TOTAL_ATTACHMENTS_MB = 22.0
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


def compress_for_email_if_needed(video_path: Path, max_mb: float = MAX_ATTACHMENT_MB) -> Path:
    """Keep video attachment strictly under max_mb so Gmail never rejects it."""
    size_mb = video_path.stat().st_size / (1024 * 1024)
    if size_mb <= max_mb:
        return video_path

    compressed = video_path.with_name(f"{video_path.stem}_email_preview.mp4")
    print(
        f"[gmail] Video is {size_mb:.1f} MB (> {max_mb:.1f} MB); "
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


def _build_email_message(
    user: str,
    recipient: str,
    subject: str,
    body_text: str,
    attachment_path: Path | None = None,
    attachments: list[Path] | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> tuple[EmailMessage, str, int]:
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

    all_files: list[Path] = []
    if attachment_path:
        all_files.append(Path(attachment_path))
    if attachments:
        for p in attachments:
            if p:
                all_files.append(Path(p))

    total_attached_mb = 0.0
    attached_count = 0
    for fpath in all_files:
        if not fpath.exists():
            continue
        suffix = fpath.suffix.lower()
        attach_file = fpath
        if suffix == ".mp4":
            attach_file = compress_for_email_if_needed(fpath)
            maintype, subtype = "video", "mp4"
        elif suffix in (".jpg", ".jpeg"):
            maintype, subtype = "image", "jpeg"
        elif suffix == ".png":
            maintype, subtype = "image", "png"
        else:
            guess, _ = mimetypes.guess_type(str(fpath))
            if guess and "/" in guess:
                maintype, subtype = guess.split("/", 1)
            else:
                maintype, subtype = "application", "octet-stream"

        size_mb = attach_file.stat().st_size / (1024 * 1024)
        if total_attached_mb + size_mb <= MAX_TOTAL_ATTACHMENTS_MB:
            msg.add_attachment(
                attach_file.read_bytes(),
                maintype=maintype,
                subtype=subtype,
                filename=fpath.name,
            )
            total_attached_mb += size_mb
            attached_count += 1
        else:
            print(
                f"[gmail] Skipping attachment {fpath.name} ({size_mb:.1f} MB) to stay under "
                f"{MAX_TOTAL_ATTACHMENTS_MB:.0f} MB Gmail limit (Drive link included)."
            )
    return msg, msg_id, attached_count


def send_email(
    subject: str,
    body_text: str,
    attachment_path: Path | None = None,
    attachments: list[Path] | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> str:
    """Send an email via Gmail SMTP SSL with optional MP4/JPG attachments and return its Message-ID."""
    user, app_pw, recipient = _gmail_creds()
    msg, msg_id, attached_count = _build_email_message(
        user=user,
        recipient=recipient,
        subject=subject,
        body_text=body_text,
        attachment_path=attachment_path,
        attachments=attachments,
        in_reply_to=in_reply_to,
        references=references,
    )
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=45) as smtp:
        smtp.login(user, app_pw)
        smtp.send_message(msg)

    print(f"[gmail] Sent email '{subject}' (Message-ID={msg_id}, attachments={attached_count})")
    return msg_id


def send_emails_batch(
    email_specs: list[dict[str, Any]],
    delay_between_sec: float = 0.45,
) -> list[str]:
    """Send multiple separate Gmail threads over one SMTP SSL connection and return their Message-IDs."""
    if not email_specs:
        return []
    user, app_pw, recipient = _gmail_creds()
    msg_ids: list[str] = []
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
        smtp.login(user, app_pw)
        for idx, spec in enumerate(email_specs):
            msg, msg_id, attached_count = _build_email_message(
                user=user,
                recipient=recipient,
                subject=str(spec["subject"]),
                body_text=str(spec["body_text"]),
                attachment_path=spec.get("attachment_path"),
                attachments=spec.get("attachments"),
                in_reply_to=spec.get("in_reply_to"),
                references=spec.get("references"),
            )
            smtp.send_message(msg)
            msg_ids.append(msg_id)
            print(
                f"[gmail] Sent ({idx + 1}/{len(email_specs)}) '{spec['subject']}' "
                f"(Message-ID={msg_id}, attachments={attached_count})"
            )
            if idx + 1 < len(email_specs) and delay_between_sec > 0:
                time.sleep(delay_between_sec)
    return msg_ids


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


def _extract_option_numbers(raw_args: str) -> list[int]:
    """Parse option numbers like '1, 3, 5', '#2 and #4', or 'all' into deduplicated sorted/ordered ints 1..6."""
    if re.search(r"\bALL\b", raw_args, flags=re.IGNORECASE):
        return [1, 2, 3, 4, 5, 6]
    nums: list[int] = []
    for tok in re.findall(r"\d+", raw_args):
        val = int(tok)
        if 1 <= val <= 6 and val not in nums:
            nums.append(val)
    return nums


def parse_idea_reply_command(reply_text: str) -> dict[str, Any] | None:
    """Parse ultra-simple mobile replies inside a standalone per-idea Gmail thread.

    Supports:
      - NOW / APPROVE NOW / YES NOW / PUBLISH NOW / LIVE / PICK NOW / LONG NOW -> NOW
      - YES / Y / OK / GO / APPROVE / PUBLISH / UPLOAD / SCHEDULE / PICK / LONG -> APPROVE
      - PREVIEW / DRAFT / SHOW / CHECK -> PREVIEW
      - SKIP / NO / N / PASS / CANCEL / REJECT -> SKIP
      - CUSTOM NOW: <topic> / CUSTOM PREVIEW: <topic> / CUSTOM: <topic>
      - EDIT: <feedback>
    """
    clean = _strip_quoted_reply(reply_text)
    if not clean:
        return None

    first_line = next((ln.strip() for ln in clean.splitlines() if ln.strip()), "")
    if not first_line:
        return None

    # Edit / feedback
    m_edit = re.match(r"^EDIT\s*:\s*(.+)$", clean, flags=re.IGNORECASE | re.DOTALL)
    if m_edit and m_edit.group(1).strip():
        return {"command": "EDIT", "topic": "", "feedback": m_edit.group(1).strip()}

    # Custom topic override right inside any Long thread
    m_c_now = re.match(r"^(?:LONG(?:\s+VIDEO)?\s+)?CUSTOM\s+NOW\s*:\s*(.+)$", first_line, flags=re.IGNORECASE)
    if m_c_now and m_c_now.group(1).strip():
        return {"command": "CUSTOM_NOW", "topic": m_c_now.group(1).strip(), "feedback": ""}

    m_c_prev = re.match(r"^(?:LONG(?:\s+VIDEO)?\s+)?CUSTOM\s+PREVIEW\s*:\s*(.+)$", first_line, flags=re.IGNORECASE)
    if m_c_prev and m_c_prev.group(1).strip():
        return {"command": "CUSTOM_PREVIEW", "topic": m_c_prev.group(1).strip(), "feedback": ""}

    m_c = re.match(r"^(?:LONG(?:\s+VIDEO)?\s+)?CUSTOM\s*:\s*(.+)$", first_line, flags=re.IGNORECASE)
    if m_c and m_c.group(1).strip():
        return {"command": "CUSTOM", "topic": m_c.group(1).strip(), "feedback": ""}

    upper = first_line.upper()

    # Immediate publish
    if re.match(
        r"^(?:NOW|LIVE|APPROVE\s+NOW|YES\s+NOW|PUBLISH\s+NOW|UPLOAD\s+NOW|POST\s+NOW|PICK\s+NOW|LONG\s+NOW)\b",
        upper,
    ):
        return {"command": "NOW", "topic": "", "feedback": ""}

    # Preview before uploading
    if re.match(r"^(?:PREVIEW|LONG\s+PREVIEW|SHORT\s+PREVIEW|DRAFT|SHOW|CHECK)\b", upper):
        return {"command": "PREVIEW", "topic": "", "feedback": ""}

    # Skip / dismiss
    if re.match(r"^(?:SKIP|NO|N|PASS|CANCEL|REJECT|IGNORE|DISMISS|DELETE)\b", upper):
        return {"command": "SKIP", "topic": "", "feedback": ""}

    # Approve & auto-schedule at peak active-viewer hour
    if re.match(
        r"^(?:YES|Y|YEP|YEAH|OK|OKAY|GO|DO\s+IT|MAKE\s+IT|START|APPROVE|APPROVED|PUBLISH|UPLOAD|SCHEDULE|PICK|LONG)\b",
        upper,
    ):
        return {"command": "APPROVE", "topic": "", "feedback": ""}

    return None


def _parse_single_line_command(line: str, full_clean_text: str) -> dict[str, Any] | None:
    upper = line.upper()

    # Long-form custom topic commands (check before generic LONG!)
    m_lc_now = re.match(r"^LONG(?:\s+VIDEO)?\s+CUSTOM\s+NOW\s*:\s*(.+)$", line, flags=re.IGNORECASE)
    if m_lc_now and m_lc_now.group(1).strip():
        return {"command": "LONG_CUSTOM_NOW", "picks": [], "topic": m_lc_now.group(1).strip(), "feedback": ""}

    m_lc_prev = re.match(r"^LONG(?:\s+VIDEO)?\s+CUSTOM\s+PREVIEW\s*:\s*(.+)$", line, flags=re.IGNORECASE)
    if m_lc_prev and m_lc_prev.group(1).strip():
        return {"command": "LONG_CUSTOM_PREVIEW", "picks": [], "topic": m_lc_prev.group(1).strip(), "feedback": ""}

    m_lc = re.match(r"^LONG(?:\s+VIDEO)?\s+CUSTOM\s*:\s*(.+)$", line, flags=re.IGNORECASE)
    if m_lc and m_lc.group(1).strip():
        return {"command": "LONG_CUSTOM", "picks": [], "topic": m_lc.group(1).strip(), "feedback": ""}

    # Long-form numbered picks (accepts `LONG 1, 4`, `LONG L1, L4`, `LONG VIDEO 2`, `LONG VIDEOS 1 and 3`, `L1, L4`)
    m_l_now = re.match(r"^LONG(?:\s+VIDEOS?)?\s+NOW\b[:\s]*(.*)$", line, flags=re.IGNORECASE)
    if m_l_now:
        picks = _extract_option_numbers(m_l_now.group(1))
        if picks:
            return {"command": "LONG_NOW", "picks": picks, "topic": "", "feedback": ""}

    m_l_prev = re.match(r"^LONG(?:\s+VIDEOS?)?\s+PREVIEW\b[:\s]*(.*)$", line, flags=re.IGNORECASE)
    if m_l_prev:
        picks = _extract_option_numbers(m_l_prev.group(1))
        if picks:
            return {"command": "LONG_PREVIEW", "picks": picks, "topic": "", "feedback": ""}

    m_l = re.match(r"^(?:LONG(?:\s+VIDEOS?)?\b|L(?=[1-6]\b))[:\s]*(.*)$", line, flags=re.IGNORECASE)
    if m_l:
        raw_arg = line if re.match(r"^L[1-6]\b", line, flags=re.IGNORECASE) else m_l.group(1)
        picks = _extract_option_numbers(raw_arg)
        if picks:
            return {"command": "LONG", "picks": picks, "topic": "", "feedback": ""}

    # Shorts batch commands (accepts `PICK`, `SHORT`, `SHORTS`, `REEL`, `REELS`)
    m_pick_now = re.match(r"^(?:PICK|SHORTS?|REELS?)\s+NOW\b[:\s]*(.*)$", line, flags=re.IGNORECASE)
    if m_pick_now:
        picks = _extract_option_numbers(m_pick_now.group(1))
        if picks:
            return {"command": "PICK_NOW", "picks": picks, "topic": "", "feedback": ""}

    m_preview = re.match(r"^(?:PREVIEW|SHORTS?\s+PREVIEW|REELS?\s+PREVIEW)\b[:\s]*(.*)$", line, flags=re.IGNORECASE)
    if m_preview:
        picks = _extract_option_numbers(m_preview.group(1))
        if picks:
            return {"command": "PREVIEW", "picks": picks, "topic": "", "feedback": ""}

    m_pick = re.match(r"^(?:PICK|SHORTS?|REELS?)\b[:\s]*(.*)$", line, flags=re.IGNORECASE)
    if m_pick:
        picks = _extract_option_numbers(m_pick.group(1))
        if picks:
            return {"command": "PICK", "picks": picks, "topic": "", "feedback": ""}

    # Single-video approval & edit commands (also accepts YES / NOW for convenience!)
    if re.match(r"^(?:APPROVE\s+NOW|YES\s+NOW|NOW)\b", upper):
        return {"command": "APPROVE_NOW", "picks": [], "topic": "", "feedback": ""}
    if re.match(r"^(?:APPROVE|YES)\b", upper):
        return {"command": "APPROVE", "picks": [], "topic": "", "feedback": ""}
    m_edit = re.match(r"^EDIT\s*:\s*(.+)$", full_clean_text, flags=re.IGNORECASE | re.DOTALL)
    if m_edit:
        return {"command": "EDIT", "picks": [], "topic": "", "feedback": m_edit.group(1).strip()}
    return None


def _split_combined_command_line(line: str) -> list[str]:
    """Split single-line combined replies like 'PICK 1, 3 and LONG 2, 4' or 'PICK 1, 3; LONG 2'."""
    if re.match(r"^(?:EDIT|LONG(?:\s+VIDEO)?\s+CUSTOM)", line, flags=re.IGNORECASE):
        return [line]
    # Split on ';', '|', or ' and ' right before a second command keyword
    parts = re.split(
        r"\s*(?:;|\||\band\b)\s*(?=(?:PICK|PREVIEW|SHORTS?|REELS?|LONG(?:\s+VIDEOS?)?|L[1-6]\b))",
        line,
        flags=re.IGNORECASE,
    )
    return [p.strip() for p in parts if p.strip()]


def parse_reply_commands(reply_text: str) -> list[dict[str, Any]]:
    """Parse one or more commands from a reply email (supports multi-line AND single-line combined replies!)."""
    clean = _strip_quoted_reply(reply_text)
    if not clean:
        return []
    commands: list[dict[str, Any]] = []
    for raw_line in clean.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        for sub_line in _split_combined_command_line(line):
            cmd = _parse_single_line_command(sub_line, clean)
            if cmd:
                commands.append(cmd)
                if cmd["command"] == "EDIT":
                    return commands
    return commands


def parse_reply_command(reply_text: str) -> dict[str, Any] | None:
    """Return the first parsed command from a reply email (backward-compatible helper)."""
    cmds = parse_reply_commands(reply_text)
    return cmds[0] if cmds else None


def _norm_subject(subj: str) -> str:
    return re.sub(r"^(?:re:\s*|fwd:\s*)+", "", (subj or "").strip(), flags=re.IGNORECASE).lower()


def find_replies_for_idea_threads(
    idea_threads: list[dict[str, Any]],
    lookback_days: int = 8,
) -> dict[str, dict[str, Any]]:
    """Single-session IMAP scan matching newest user replies across ALL active per-idea Gmail threads.

    Returns mapping: {idea_id: parsed_reply_dict}.
    """
    if not idea_threads:
        return {}

    user, app_pw, _ = _gmail_creds()
    since_str = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%d-%b-%Y")

    # Pre-index each thread's tracked Message-IDs and normalized subject
    thread_index: list[tuple[dict[str, Any], set[str], str, set[str]]] = []
    for th in idea_threads:
        tracked = {
            mid.strip()
            for mid in (th.get("email_message_id"), th.get("latest_bot_message_id"))
            if mid and str(mid).strip()
        }
        exp_subj = _norm_subject(th.get("email_subject", ""))
        proc_ids = set(th.get("processed_reply_message_ids") or [])
        thread_index.append((th, tracked, exp_subj, proc_ids))

    matched: dict[str, dict[str, Any]] = {}

    with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
        imap.login(user, app_pw)
        imap.select("INBOX")

        status, data = imap.search(None, f"(SINCE {since_str})")
        if status != "OK" or not data or not data[0]:
            return {}

        msg_nums = data[0].split()
        # Scan newest messages first (cap at last 150 inbox messages for speed)
        for num in reversed(msg_nums[-150:]):
            if len(matched) == len(idea_threads):
                break
            # Fast header peek first so we skip bot messages and unrelated mail without downloading big bodies
            st_h, hdr_data = imap.fetch(num, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES SUBJECT DATE X-DAILY-REEL-BOT)])")
            if st_h != "OK" or not hdr_data or not hdr_data[0] or not isinstance(hdr_data[0][1], bytes):
                continue
            hdr_msg = email.message_from_bytes(hdr_data[0][1])
            if hdr_msg.get(BOT_HEADER_NAME):
                continue

            reply_msg_id = (hdr_msg.get("Message-ID") or "").strip()
            in_reply_to = (hdr_msg.get("In-Reply-To") or "").strip()
            references = (hdr_msg.get("References") or "").strip()
            subject = _decode_mime_header(hdr_msg.get("Subject", ""))
            norm_s = _norm_subject(subject)

            target_thread: dict[str, Any] | None = None
            for th, tracked, exp_subj, proc_ids in thread_index:
                iid = th["idea_id"]
                if iid in matched:
                    continue
                if reply_msg_id and reply_msg_id in proc_ids:
                    continue
                if in_reply_to or references:
                    hit = any(mid in in_reply_to or mid in references for mid in tracked)
                    if not hit and exp_subj and norm_s == exp_subj:
                        hit = True
                else:
                    hit = bool(exp_subj and norm_s == exp_subj)
                if hit:
                    target_thread = th
                    break

            if not target_thread:
                continue

            # Fetch full message only for matched threads!
            st_b, msg_data = imap.fetch(num, "(RFC822)")
            if st_b != "OK" or not msg_data or not msg_data[0] or not isinstance(msg_data[0][1], bytes):
                continue
            parsed = email.message_from_bytes(msg_data[0][1])
            body = _extract_plain_body(parsed)
            cmd = parse_idea_reply_command(body)
            if cmd:
                date_hdr = parsed.get("Date", "")
                try:
                    dt_iso = parsedate_to_datetime(date_hdr).isoformat()
                except Exception:
                    dt_iso = ""
                matched[target_thread["idea_id"]] = {
                    **cmd,
                    "reply_message_id": reply_msg_id,
                    "reply_subject": subject,
                    "reply_date": dt_iso,
                }
            else:
                snippet = _strip_quoted_reply(body).replace("\n", " | ")[:120]
                print(f"[gmail] Saw reply on idea thread '{subject}' but no command parsed: '{snippet}'")

    return matched


def _search_imap_replies_for_thread(
    search_tag: str,
    tracked_msg_ids: set[str],
    expected_subj: str,
    processed_ids: set[str],
    allowed_commands: set[str],
) -> dict[str, Any] | None:
    user, app_pw, _ = _gmail_creds()
    with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
        imap.login(user, app_pw)
        imap.select("INBOX")

        status, data = imap.search(None, f'(SUBJECT "{search_tag}")')
        if status != "OK" or not data or not data[0]:
            return None

        msg_nums = data[0].split()
        # Check newest messages first
        for num in reversed(msg_nums[-30:]):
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

            in_reply_to = (parsed.get("In-Reply-To") or "").strip()
            references = (parsed.get("References") or "").strip()
            subject = _decode_mime_header(parsed.get("Subject", ""))
            norm_subj = _norm_subject(subject)

            if in_reply_to or references:
                thread_matches = any(
                    mid in in_reply_to or mid in references for mid in tracked_msg_ids
                )
            elif expected_subj:
                thread_matches = norm_subj == expected_subj
            else:
                thread_matches = search_tag.lower() in norm_subj

            if not thread_matches:
                continue

            body = _extract_plain_body(parsed)
            cmds = [c for c in parse_reply_commands(body) if c["command"] in allowed_commands]
            if cmds:
                date_hdr = parsed.get("Date", "")
                try:
                    dt_iso = parsedate_to_datetime(date_hdr).isoformat()
                except Exception:
                    dt_iso = ""
                return {
                    **cmds[0],
                    "commands": cmds,
                    "reply_message_id": reply_msg_id,
                    "reply_subject": subject,
                    "reply_date": dt_iso,
                }
            else:
                snippet = _strip_quoted_reply(body).replace("\n", " | ")[:120]
                print(f"[gmail] Saw reply on thread '{subject}' but no matching command parsed: '{snippet}'")
    return None


def find_reply_for_job(job: dict[str, Any]) -> dict[str, Any] | None:
    """Check Gmail inbox via IMAP for APPROVE / APPROVE NOW / EDIT: reply to a pending job."""
    tracked_msg_ids = {
        mid.strip()
        for mid in (job.get("email_message_id"), job.get("latest_bot_message_id"))
        if mid and mid.strip()
    }
    expected_subj = _norm_subject(job.get("email_subject") or "")
    subj_raw = job.get("email_subject") or ""
    if subj_raw.startswith("[Short #") or subj_raw.startswith("[Long #"):
        # Extract prefix like `[Short #1 · 2026-12-30]` or fallback to date
        bracket_end = subj_raw.find("]")
        date_tag = subj_raw[: bracket_end + 1] if bracket_end != -1 else job.get("date", "")
    elif job.get("format") == "longform":
        date_tag = f"[Daily Long {job.get('date', '')}"
    else:
        date_tag = f"[Daily Reel {job.get('date', '')}"
    processed_ids = set(job.get("processed_reply_message_ids") or [])
    return _search_imap_replies_for_thread(
        search_tag=date_tag,
        tracked_msg_ids=tracked_msg_ids,
        expected_subj=expected_subj,
        processed_ids=processed_ids,
        allowed_commands={"APPROVE", "APPROVE_NOW", "EDIT"},
    )


def find_reply_for_batch(batch: dict[str, Any]) -> dict[str, Any] | None:
    """Check Gmail inbox via IMAP for PICK / PREVIEW / LONG / LONG CUSTOM replies on a legacy Daily Pitch."""
    tracked_msg_ids = {
        mid.strip()
        for mid in (batch.get("email_message_id"), batch.get("latest_bot_message_id"))
        if mid and mid.strip()
    }
    expected_subj = _norm_subject(batch.get("email_subject") or "")
    pitch_tag = f"[Daily Pitch {batch.get('date', '')}]"
    processed_ids = set(batch.get("processed_reply_message_ids") or [])
    return _search_imap_replies_for_thread(
        search_tag=pitch_tag,
        tracked_msg_ids=tracked_msg_ids,
        expected_subj=expected_subj,
        processed_ids=processed_ids,
        allowed_commands={
            "PICK",
            "PICK_NOW",
            "PREVIEW",
            "LONG",
            "LONG_NOW",
            "LONG_PREVIEW",
            "LONG_CUSTOM",
            "LONG_CUSTOM_NOW",
            "LONG_CUSTOM_PREVIEW",
        },
    )

