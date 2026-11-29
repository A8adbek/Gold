"""The wire protocol and durable at-most-once spool submission."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import re
import sqlite3
from uuid import UUID

from pypdf import PdfReader

LIMIT = 30 * 1024 * 1024
COMMAND_LIMIT = 8192
ID = re.compile(r"[A-Za-z0-9_-]{10,128}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")


def make_command(pdf, pdf_id, job_id, copies=1, action="print"):
    return {
        "version": 1, "job_id": str(job_id), "pdf_id": pdf_id,
        "size": len(pdf), "sha256": sha256(pdf).hexdigest(), "copies": copies,
        "approved": True, "action": action,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def read_command(raw, name):
    if len(raw) > COMMAND_LIMIT:
        raise ValueError("Buyruq hajmi katta")
    job = json.loads(raw)
    if not isinstance(job, dict):
        raise ValueError("JSON obyekt kerak")
    job_id = job.get("job_id", "")
    if not isinstance(job_id, str) or str(UUID(job_id)) != job_id or name != f"PRINT-{job_id}.json":
        raise ValueError("Job ID yoki buyruq nomi xato")
    if type(job.get("version")) is not int or job["version"] != 1 or job.get("approved") is not True:
        raise ValueError("Buyruq tasdiqlanmagan yoki versiyasi xato")
    if job.get("action") not in ("print", "dry-run"):
        raise ValueError("Amal xato")
    for key, pattern in (("pdf_id", ID), ("sha256", HASH)):
        if not isinstance(job.get(key), str) or not pattern.fullmatch(job[key]):
            raise ValueError(f"{key} xato")
    for key, upper in (("copies", 10), ("size", LIMIT)):
        if type(job.get(key)) is not int or not 1 <= job[key] <= upper:
            raise ValueError(f"{key} xato")
    created = datetime.fromisoformat(job["created_at"])
    if created.tzinfo is None:
        raise ValueError("Buyruq vaqti xato")
    age = (datetime.now(timezone.utc) - created).total_seconds()
    if not -300 <= age <= 86400:
        raise ValueError("Buyruq muddati 24 soat")
    return job


def validate_pdf(data):
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise ValueError("PDF to‘liq emas")
    with BytesIO(data) as stream:
        pdf = PdfReader(stream, strict=True)
        if pdf.is_encrypted or len(pdf.pages) != 1:
            raise ValueError("Parolsiz bir sahifali PDF kerak")
        page = pdf.pages[0]
        if page.rotation or float(page.user_unit) != 1:
            raise ValueError("PDF sahifa masshtabi yoki burilishi xato")
        for box in (page.mediabox, page.cropbox):
            expected = (0, 0, 210 * 72 / 25.4, 297 * 72 / 25.4)
            if any(abs(float(a) - b) > 0.75 for a, b in zip(box, expected)):
                raise ValueError("A4 tik sahifa kerak")
        if page.get_contents() is None:
            raise ValueError("PDF sahifa bo‘sh")
        page.get_contents().get_data()


def check_pdf(data, job):
    if len(data) != job["size"] or sha256(data).hexdigest() != job["sha256"]:
        raise ValueError("PDF hajmi yoki SHA-256 mos kelmadi")
    validate_pdf(data)


def open_db(path):
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("""CREATE TABLE IF NOT EXISTS jobs (
        job_id TEXT PRIMARY KEY, command_id TEXT UNIQUE NOT NULL,
        pdf_id TEXT NOT NULL, copies INTEGER NOT NULL, approved INTEGER NOT NULL,
        status TEXT NOT NULL, day TEXT NOT NULL)""")
    db.commit()
    return db


def process(db, job, command_id, data, live, submit):
    duplicate = db.execute(
        "SELECT status FROM jobs WHERE job_id=? OR command_id=?",
        (job["job_id"], command_id),
    ).fetchone()
    if duplicate:
        return duplicate[0]
    check_pdf(data, job)
    if job["action"] == "print" and not live:
        return "NAVBATDA"
    dry = job["action"] == "dry-run"
    status = "SINOV_TAYYOR" if dry else "TEKSHIRISH_KERAK"
    with db:
        reserved = db.execute("INSERT OR IGNORE INTO jobs VALUES (?,?,?,?,?,?,date('now','localtime'))",
                              (job["job_id"], command_id, job["pdf_id"], job["copies"], 1, status))
    if not reserved.rowcount or dry:
        return status
    # A crash after this point must never trigger an automatic reprint.
    submit(data, job["copies"])
    with db:
        db.execute("UPDATE jobs SET status='WINDOWS_QABUL_QILDI' WHERE job_id=?", (job["job_id"],))
    return "WINDOWS_QABUL_QILDI"
