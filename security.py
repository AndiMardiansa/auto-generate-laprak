"""Security helpers for LabCraft: password hashing (Argon2id), CSRF,
login rate limits, image-upload validation, email password reset,
Google OAuth (UAD only) and TOTP MFA.

Semua rahasia (SMTP, Google OAuth) hanya dibaca dari environment
variable — tidak ada kredensial yang di-hardcode di sini.
"""
import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import smtplib
import time
import urllib.parse
import urllib.request
from email.message import EmailMessage

from PIL import Image

# Batas decompression bomb: tolak gambar di atas 50 megapiksel.
Image.MAX_IMAGE_PIXELS = 50_000_000

# ---------------------------------------------------------------------------
# Password hashing: Argon2id untuk hash baru, verifikasi hash lama (scrypt
# Werkzeug) tetap didukung sampai semuanya ter-upgrade transparan.
# ---------------------------------------------------------------------------
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from werkzeug.security import check_password_hash as _wk_check

_ARGON2 = PasswordHasher()  # default Argon2id, parameter OWASP


def hash_password(password: str) -> str:
    """Hash password baru dengan Argon2id."""
    return _ARGON2.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    """Verifikasi password terhadap hash Argon2id maupun scrypt lama."""
    if not stored_hash or not password:
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return _ARGON2.verify(stored_hash, password)
        except VerifyMismatchError:
            return False
        except Exception:
            return False
    return _wk_check(stored_hash, password)


def is_legacy_hash(stored_hash: str) -> bool:
    """True kalau hash masih format lama (scrypt Werkzeug) dan perlu upgrade."""
    return bool(stored_hash) and not stored_hash.startswith("$argon2")


def make_unusable_password_hash() -> str:
    """Hash acak untuk akun yang loginnya hanya lewat Google (tidak bisa ditebak)."""
    return _ARGON2.hash(secrets.token_urlsafe(32))


# ---------------------------------------------------------------------------
# CSRF: satu token per sesi, dikirim lewat hidden field (form) atau header
# X-CSRF-Token (fetch JSON). Validasi pakai compare_digest.
# ---------------------------------------------------------------------------
def get_csrf_token(session: dict) -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def validate_csrf(session: dict, request) -> bool:
    """Cek token CSRF dari form field atau header X-CSRF-Token."""
    expected = session.get("csrf_token")
    if not expected:
        return False
    supplied = ""
    if request.form:
        supplied = request.form.get("csrf_token") or ""
    if not supplied:
        supplied = request.headers.get("X-CSRF-Token") or ""
    if not supplied:
        try:
            data = request.get_json(silent=True) or {}
            supplied = data.get("csrf_token") or ""
        except Exception:
            supplied = ""
    return bool(supplied) and hmac.compare_digest(supplied, expected)


# ---------------------------------------------------------------------------
# Rate limit login / forgot-password: maks 5 percobaan gagal per 15 menit
# per (IP + identifier). Disimpan di SQLite supaya berlaku lintas worker.
# ---------------------------------------------------------------------------
RATE_LIMIT_MAX = 5
RATE_LIMIT_WINDOW_SECONDS = 15 * 60


def check_rate_limit(conn, ip: str, identifier: str) -> bool:
    """True kalau masih boleh mencoba; False kalau sudah kena limit."""
    cutoff = time.time() - RATE_LIMIT_WINDOW_SECONDS
    row = conn.execute(
        "SELECT COUNT(*) FROM login_attempts WHERE ip = ? AND identifier = ? AND attempted_at > ?",
        (ip or "unknown", (identifier or "").lower(), cutoff),
    ).fetchone()
    return (row[0] if row else 0) < RATE_LIMIT_MAX


def record_failed_attempt(conn, ip: str, identifier: str) -> None:
    conn.execute(
        "INSERT INTO login_attempts (ip, identifier, attempted_at) VALUES (?, ?, ?)",
        (ip or "unknown", (identifier or "").lower(), time.time()),
    )
    # Bersihkan catatan lama supaya tabel tidak membengkak.
    conn.execute(
        "DELETE FROM login_attempts WHERE attempted_at < ?",
        (time.time() - RATE_LIMIT_WINDOW_SECONDS,),
    )


def clear_attempts(conn, ip: str, identifier: str) -> None:
    conn.execute(
        "DELETE FROM login_attempts WHERE ip = ? AND identifier = ?",
        (ip or "unknown", (identifier or "").lower()),
    )


# ---------------------------------------------------------------------------
# Rate limit Tanya Milo: maks 20 pesan per jam per user. Tabel terpisah
# (milo_chat_usage) supaya tidak tercampur dengan login_attempts.
# ---------------------------------------------------------------------------
MILO_CHAT_MAX_PER_HOUR = 20
MILO_CHAT_WINDOW_SECONDS = 60 * 60


def milo_chat_allowed(conn, user_id: int) -> bool:
    """True kalau user masih boleh mengirim pesan Milo dalam 1 jam terakhir."""
    cutoff = time.time() - MILO_CHAT_WINDOW_SECONDS
    row = conn.execute(
        "SELECT COUNT(*) FROM milo_chat_usage WHERE user_id = ? AND sent_at > ?",
        (user_id, cutoff),
    ).fetchone()
    return (row[0] if row else 0) < MILO_CHAT_MAX_PER_HOUR


def milo_chat_record(conn, user_id: int) -> None:
    conn.execute(
        "INSERT INTO milo_chat_usage (user_id, sent_at) VALUES (?, ?)",
        (user_id, time.time()),
    )
    # Bersihkan catatan lama supaya tabel tidak membengkak.
    conn.execute(
        "DELETE FROM milo_chat_usage WHERE sent_at < ?",
        (time.time() - MILO_CHAT_WINDOW_SECONDS,),
    )


# ---------------------------------------------------------------------------
# Validasi upload gambar (API boundary): hanya png/jpeg/webp, maks 5 MB
# per file, dan isi file HARUS gambar asli (dicek lewat Pillow), bukan
# sekadar header data URL yang dipercaya begitu saja.
# ---------------------------------------------------------------------------
ALLOWED_IMAGE_MIMES = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB per file


def validate_image_data_url(data_url: str) -> tuple[str, bytes]:
    """Validasi data URL gambar. Kembalikan (mime, raw_bytes) atau raise ValueError."""
    if not data_url or "," not in data_url:
        raise ValueError("Data gambar tidak valid.")
    header, b64_data = data_url.split(",", 1)
    mime = None
    for allowed_mime in ALLOWED_IMAGE_MIMES:
        if allowed_mime in header.lower():
            mime = allowed_mime
            break
    if mime is None:
        raise ValueError("Jenis gambar tidak diizinkan. Hanya PNG, JPEG, atau WEBP.")
    try:
        raw = base64.b64decode(b64_data, validate=True)
    except Exception:
        raise ValueError("Data gambar rusak (bukan base64 yang valid).")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Ukuran gambar melebihi batas 5 MB per file.")
    if len(raw) == 0:
        raise ValueError("File gambar kosong.")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img_format = img.format
            img.load()  # paksa decode penuh — file rusak/bohongan ketahuan di sini
    except Image.DecompressionBombError:
        raise ValueError("Gambar terlalu besar (melebihi 50 megapiksel).")
    except Exception:
        raise ValueError("File bukan gambar yang valid.")
    if img_format != ALLOWED_IMAGE_MIMES[mime]:
        raise ValueError("Isi file tidak cocok dengan jenis gambar yang dinyatakan.")
    return mime, raw


def validate_image_lists(payload: dict, keys=("pretestImages", "resultImages", "posttestImages")) -> None:
    """Validasi semua daftar gambar di payload API. Raise ValueError kalau ada yang lolos."""
    for key in keys:
        images = payload.get(key) or []
        if not isinstance(images, list):
            continue
        for idx, img in enumerate(images, start=1):
            if not isinstance(img, dict):
                continue
            data_url = img.get("dataUrl") or ""
            if not data_url:
                continue
            try:
                validate_image_data_url(data_url)
            except ValueError as err:
                raise ValueError(f"Gambar {key} #{idx}: {err}")


# ---------------------------------------------------------------------------
# Reset password lewat email: token acak disimpan sebagai hash SHA-256,
# berlaku 1 jam, sekali pakai. Email dikirim via SMTP dari env var.
# ---------------------------------------------------------------------------
RESET_TOKEN_TTL_SECONDS = 60 * 60  # 1 jam


def create_reset_token(conn, user_id: int) -> str:
    """Buat token reset baru; yang disimpan di DB hanya hash-nya. Kembalikan token mentah."""
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = time.time() + RESET_TOKEN_TTL_SECONDS
    conn.execute(
        "DELETE FROM password_reset_tokens WHERE user_id = ? OR expires_at < ?",
        (user_id, time.time()),
    )
    conn.execute(
        "INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, used) VALUES (?, ?, ?, 0)",
        (user_id, token_hash, expires_at),
    )
    return token


def find_reset_token_user(conn, token: str):
    """Cari user_id dari token reset yang masih berlaku & belum dipakai. None kalau tidak valid."""
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = conn.execute(
        "SELECT user_id, expires_at, used FROM password_reset_tokens WHERE token_hash = ?",
        (token_hash,),
    ).fetchone()
    if not row:
        return None
    if row["used"] or row["expires_at"] < time.time():
        return None
    return row["user_id"]


def consume_reset_token(conn, token: str) -> None:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    conn.execute("UPDATE password_reset_tokens SET used = 1 WHERE token_hash = ?", (token_hash,))


def smtp_configured() -> bool:
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD"))


def send_reset_email(to_email: str, reset_url: str) -> None:
    """Kirim email link reset via SMTP (env: SMTP_HOST, SMTP_PORT, SMTP_USER,
    SMTP_PASSWORD, SMTP_FROM). Raise kalau gagal."""
    host = os.environ.get("SMTP_HOST", "")
    port = int(os.environ.get("SMTP_PORT") or 587)
    user = os.environ.get("SMTP_USER", "")
    password = os.environ.get("SMTP_PASSWORD", "")
    sender = os.environ.get("SMTP_FROM") or user
    msg = EmailMessage()
    msg["Subject"] = "Reset Kata Sandi LabCraft"
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(
        "Halo,\n\n"
        "Anda meminta reset kata sandi LabCraft. Klik link di bawah ini untuk mengatur kata sandi baru:\n\n"
        f"{reset_url}\n\n"
        "Link ini hanya berlaku 1 jam dan hanya bisa dipakai sekali. "
        "Jika Anda tidak pernah meminta reset, abaikan email ini — kata sandi Anda tetap aman.\n\n"
        "— LabCraft, LabTIF UAD"
    )
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
        try:
            server.starttls()
        except smtplib.SMTPException:
            pass
    try:
        server.login(user, password)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Google OAuth (login UAD): Authorization Code flow manual via urllib
# (tanpa dependensi tambahan). HANYA akun @webmail.uad.ac.id yang diterima
# — dicek dari klaim `hd` DAN domain email pada ID token yang diverifikasi
# lewat endpoint tokeninfo Google.
# ---------------------------------------------------------------------------
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
ALLOWED_GOOGLE_HD = "webmail.uad.ac.id"
ALLOWED_GOOGLE_DOMAIN = "@webmail.uad.ac.id"


def google_oauth_configured() -> bool:
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def google_auth_url(redirect_uri: str, state: str) -> str:
    params = {
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "online",
        "prompt": "select_account",
        "state": state,
    }
    return GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params)


def google_exchange_code(code: str, redirect_uri: str) -> dict:
    """Tukar authorization code dengan token. Kembalikan dict token."""
    body = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        GOOGLE_TOKEN_URL, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def google_verify_id_token(id_token: str) -> dict:
    """Verifikasi ID token lewat tokeninfo Google. Kembalikan info user
    yang terverifikasi (sub, email, hd, name) atau raise ValueError."""
    url = GOOGLE_TOKENINFO_URL + "?" + urllib.parse.urlencode({"id_token": id_token})
    with urllib.request.urlopen(url, timeout=20) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    if "error" in info:
        raise ValueError("Token Google tidak valid.")
    if info.get("aud") != os.environ.get("GOOGLE_CLIENT_ID"):
        raise ValueError("Token Google bukan untuk aplikasi ini.")
    email = (info.get("email") or "").strip().lower()
    if info.get("email_verified") != "true" or not email.endswith(ALLOWED_GOOGLE_DOMAIN):
        raise ValueError("Hanya akun @webmail.uad.ac.id yang bisa masuk.")
    if (info.get("hd") or "") != ALLOWED_GOOGLE_HD:
        raise ValueError("Hanya akun Google Workspace UAD yang bisa masuk.")
    if not info.get("sub"):
        raise ValueError("Token Google tidak lengkap.")
    return {
        "sub": info["sub"],
        "email": email,
        "name": (info.get("name") or "").strip(),
    }


# ---------------------------------------------------------------------------
# MFA (TOTP): pyotp. Secret disimpan per user; aktivasi butuh kode 6 digit
# yang benar. Akun Google mengandalkan 2FA Google sendiri.
# ---------------------------------------------------------------------------
import pyotp
import qrcode


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_provisioning_uri(secret: str, email_or_username: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email_or_username, issuer_name="LabCraft")


def totp_qr_data_uri(secret: str, email_or_username: str) -> str:
    uri = totp_provisioning_uri(secret, email_or_username)
    qr = qrcode.QRCode(box_size=6, border=2)
    qr.add_data(uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def totp_verify(secret: str, code: str) -> bool:
    if not secret or not code:
        return False
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False
    try:
        return pyotp.TOTP(secret).verify(code, valid_window=1)
    except Exception:
        return False
