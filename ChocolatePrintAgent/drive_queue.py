"""Read the dedicated queue using a desktop OAuth credential."""
import hmac
import json
import re

from queue_core import ID, LIMIT, COMMAND_LIMIT, read_command, process

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FIELDS = "id,name,mimeType,parents,trashed,size,md5Checksum"
COMMAND_NAME = re.compile(r"PRINT-[0-9a-f-]{36}\.json\Z")


def connect(path, token_file):
    import win32crypt
    from google_auth_oauthlib.flow import InstalledAppFlow

    config = json.loads(path.read_text(encoding="utf-8"))["installed"]
    if not config["client_id"].endswith(".apps.googleusercontent.com"):
        raise ValueError("Desktop OAuth credentials kerak")
    # Auth endpoints must not be defined by an arbitrary local JSON file.
    config["auth_uri"] = "https://accounts.google.com/o/oauth2/auth"
    config["token_uri"] = "https://oauth2.googleapis.com/token"
    flow = InstalledAppFlow.from_client_config(
        {"installed": config}, SCOPES, autogenerate_code_verifier=True)
    creds = flow.run_local_server(
        host="127.0.0.1", port=0, timeout_seconds=180, prompt="consent",
        authorization_prompt_message=None,
        success_message="Chocolate Print Agent hisobga ulandi. Bu oynani yopishingiz mumkin.")
    tmp = token_file.with_suffix(".tmp")
    tmp.write_bytes(win32crypt.CryptProtectData(
        creds.to_json().encode(), "Chocolate Print Agent", None, None, None, 1))
    tmp.replace(token_file)


def session(token_file):
    import win32crypt
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import AuthorizedSession

    raw = win32crypt.CryptUnprotectData(token_file.read_bytes(), None, None, None, 1)[1]
    creds = Credentials.from_authorized_user_info(json.loads(raw), SCOPES)
    return AuthorizedSession(creds, refresh_timeout=20)


class Queue:
    base = "https://www.googleapis.com/drive/v3/files"

    def __init__(self, client, folder_id):
        if not ID.fullmatch(folder_id):
            raise ValueError("Drive papka ID xato")
        self.client = client
        self.folder_id = folder_id

    def metadata(self, suffix="", **params):
        with self.client.get(self.base + suffix, params=params, timeout=15) as response:
            response.raise_for_status()
            return response.json()

    def download(self, file, limit):
        from hashlib import md5

        length = int(file.get("size", 0))
        if not 0 < length <= limit:
            raise ValueError("Drive fayli hajmi xato")
        buffer = bytearray()
        with self.client.get(self.base + "/" + file["id"], params={"alt": "media"},
                             stream=True, timeout=20) as response:
            response.raise_for_status()
            for chunk in response.iter_content(65536):
                buffer.extend(chunk)
                if len(buffer) > length:
                    raise ValueError("Drive fayli o‘zgargan")
        if len(buffer) != length or not hmac.compare_digest(
                md5(buffer, usedforsecurity=False).hexdigest(), file.get("md5Checksum", "")):
            raise ValueError("Drive fayli to‘liq emas yoki o‘zgargan")
        return bytes(buffer)

    def scan(self, db, live, submit, report):
        folder = self.metadata("/" + self.folder_id, fields="id,mimeType,trashed")
        if folder.get("trashed") or folder["mimeType"] != "application/vnd.google-apps.folder":
            raise ValueError("Navbat papkasi topilmadi")
        params = {"q": f"'{self.folder_id}' in parents and trashed=false and name contains 'PRINT-'",
                  "pageSize": 100, "fields": f"nextPageToken,files({FIELDS})",
                  "orderBy": "createdTime"}
        while True:
            result = self.metadata(**params)
            for command in result["files"]:
                if command["mimeType"] != "application/json" or not COMMAND_NAME.fullmatch(command["name"]):
                    continue
                try:
                    status = self.handle(db, command, live, submit)
                except Exception as exc:
                    status = f"XATO ({type(exc).__name__})"
                    if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
                        # Validation messages are controlled or contain only malformed input fragments.
                        status = "XATO — buyruq yoki PDF tekshiruvdan o‘tmadi"
                report(command["name"], status)
            token = result.get("nextPageToken")
            if not token:
                return
            params["pageToken"] = token

    def handle(self, db, command, live, submit):
        existing = db.execute("SELECT status FROM jobs WHERE command_id=?",
                              (command["id"],)).fetchone()
        if existing:
            return existing[0]
        job = read_command(self.download(command, COMMAND_LIMIT), command["name"])
        pdf = self.metadata("/" + job["pdf_id"], fields=FIELDS)
        if pdf.get("trashed") or pdf["mimeType"] != "application/pdf" or self.folder_id not in pdf.get("parents", []):
            raise ValueError("PDF navbat papkasida bo‘lishi kerak")
        return process(db, job, command["id"], self.download(pdf, LIMIT), live, submit)
