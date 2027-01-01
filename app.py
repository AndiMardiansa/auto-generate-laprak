import gzip
import hmac
import json
import os
import queue
import re
import secrets
import threading
import time
import uuid
from datetime import date, timedelta
from functools import wraps

from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    stream_with_context,
    url_for,
)

import security
from db import get_db, init_db
from docx_generator import (
    MODULES_META,
    build_official_filename,
    generate_report_docx,
)
from gemini_service import chat_reply, generate_report_ai_content

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GENERATED_DIR = os.path.join(BASE_DIR, "generated")
ADMIN_PASSWORD = (
    os.environ.get("LABCRAFT_ADMIN_PASSWORD")
    or os.environ.get("LAPRAKIN_ADMIN_PASSWORD")
    or "labtif-uad-admin-2026"
)
_ADMIN_FAILS: dict[str, list[float]] = {}

app = Flask(__name__)
app.secret_key = os.environ.get("LAPRAKIN_SECRET_KEY", "laprakin-labtif-uad-2026-secret")
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 60 * 60 * 24 * 7  # 7 days static cache
# Cookie sesi: HttpOnly + SameSite=Lax + Secure (situs hanya diakses via HTTPS).
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = True


@app.context_processor
def inject_csrf_token():
    """Sediakan csrf_token() di semua template (hidden field form & meta tag)."""
    return {"csrf_token": lambda: security.get_csrf_token(session)}


def csrf_protect(fn):
    """Decorator: tolak POST/PUT/DELETE tanpa token CSRF yang valid (403)."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not security.validate_csrf(session, request):
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Token CSRF tidak valid. Muat ulang halaman dan coba lagi."}), 403
                return (
                    "<h1>403</h1><p>Token CSRF tidak valid. Muat ulang halaman dan coba lagi.</p>",
                    403,
                )
        return fn(*args, **kwargs)

    return wrapper


def _is_rate_limited(conn, identifier: str) -> bool:
    """True kalau (IP + identifier) sudah kena limit 5x gagal / 15 menit."""
    ip = request.remote_addr or "unknown"
    return not security.check_rate_limit(conn, ip, identifier)


@app.after_request
def compress_response(response):
    """Gzip text/JSON/CSS/JS responses when supported by the client."""
    if getattr(response, "is_streamed", False):
        # Jangan sentuh response streaming (mis. progress NDJSON):
        # get_data() akan menunggu seluruh isi selesai dan mematikan streaming.
        return response
    if (
        response.direct_passthrough
        or response.status_code < 200
        or response.status_code >= 300
        or "Content-Encoding" in response.headers
    ):
        return response
    ctype = (response.content_type or "").split(";")[0].strip().lower()
    if ctype not in ("text/html", "text/css", "application/javascript", "text/javascript", "application/json"):
        return response
    if "gzip" not in (request.headers.get("Accept-Encoding") or "").lower():
        return response
    data = response.get_data()
    if len(data) < 512:
        return response
    compressed = gzip.compress(data, compresslevel=6)
    response.set_data(compressed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(compressed))
    response.headers.add("Vary", "Accept-Encoding")
    return response

init_db()
os.makedirs(GENERATED_DIR, exist_ok=True)


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Sesi berakhir. Silakan login kembali."}), 401
            return redirect(url_for("login"))
        return fn(*args, **kwargs)

    return wrapper


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    with get_db() as conn:
        row = conn.execute(
            "SELECT id, full_name, username, nim, email, gemini_api_key, mfa_enabled, created_at FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
    return dict(row) if row else None


_BUILTIN_ICON_COLORS = {
    "kdjk": "blue",
    "sdata": "indigo",
    "basdat": "sky",
    "statistika": "amber",
}

_VALID_DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu")

_DEFAULT_MODULE_SLOTS = {
    "sdata": {
        "Senin": ["10.00-11.30", "12.15-13.45", "15.15-16.45"],
        "Selasa": ["10.00-11.30", "12.15-13.45"],
        "Rabu": ["10.00-11.30"],
        "Kamis": ["10.00-11.30"],
    },
    "basdat": {
        "Senin": ["07.00-10.00", "12.15-15.15"],
        "Rabu": ["07.00-10.00", "15.15-18.15"],
        "Kamis": ["07.00-10.00"],
        "Jumat": ["08.30-11.30"],
    },
    "kdjk": {
        "Senin": ["08.30-11.30"],
        "Selasa": ["07.00-10.00", "15.15-18.15"],
        "Rabu": ["07.00-10.00"],
        "Kamis": ["07.00-10.00"],
        "Jumat": ["07.00-10.00"],
    },
    "statistika": {
        "Rabu": ["12.15-15.15"],
        "Kamis": ["12.15-15.15", "15.15-18.15"],
        "Jumat": ["07.00-10.00", "15.15-18.15"],
    },
}


_DEFAULT_FILENAME_FORMATS = {
    "kdjk": "{nim}_{nama}_{pertemuan}_KDJK.docx",
    "sdata": "Pert{pertemuan}_{nim3}_{nama}_SData_{slot}_{pj}.docx",
    "basdat": "Pertemuan {pertemuan}_{nim}_{nama}.docx",
    "statistika": "{nim}_{nama}_{slot}_{pj}_STATISTIKA({pertemuan}).docx",
}


def _normalize_slots(raw_slots) -> dict:
    """Normalize a day->time-slots mapping into ordered valid days."""
    if not isinstance(raw_slots, dict):
        return {}
    cleaned = {}
    for day in _VALID_DAYS:
        vals = raw_slots.get(day)
        if not vals:
            continue
        if isinstance(vals, str):
            items = [s.strip() for s in vals.split(",") if s.strip()]
        elif isinstance(vals, list):
            items = [str(s).strip() for s in vals if str(s).strip()]
        else:
            items = []
        if items:
            cleaned[day] = items
    return cleaned


def get_all_modules_meta() -> dict:
    """Return built-in modules merged with admin-added/edited modules from SQLite."""
    merged = {}
    for key, meta in MODULES_META.items():
        merged[key] = {
            **meta,
            "icon_color": _BUILTIN_ICON_COLORS.get(key, "blue"),
            "slots": _DEFAULT_MODULE_SLOTS.get(key, {}),
            "filename_format": _DEFAULT_FILENAME_FORMATS.get(key, "{nim}_{nama}_{pertemuan}_Laporan.docx"),
            "is_custom": False,
        }
    with get_db() as conn:
        rows = conn.execute(
            "SELECT module_key, name, short, meetings, tools, needs_pj, topics_json, slots_json, filename_format, icon_color FROM custom_modules ORDER BY id ASC"
        ).fetchall()
    for row in rows:
        mkey = row["module_key"]
        try:
            topics = json.loads(row["topics_json"] or "[]")
            if not isinstance(topics, list):
                topics = []
        except Exception:
            topics = []
        try:
            raw_slots = json.loads(row["slots_json"] or "{}")
            slots = _normalize_slots(raw_slots)
        except Exception:
            slots = {}
        if not slots and mkey in _DEFAULT_MODULE_SLOTS:
            slots = _DEFAULT_MODULE_SLOTS[mkey]
        fmt = (row["filename_format"] or "").strip() or _DEFAULT_FILENAME_FORMATS.get(
            mkey, "{nim}_{nama}_{pertemuan}_{short}.docx"
        )
        merged[mkey] = {
            "name": row["name"],
            "short": row["short"],
            "meetings": int(row["meetings"] or len(topics) or 14),
            "tools": row["tools"],
            "needs_pj": bool(row["needs_pj"]),
            "topics": [str(t) for t in topics],
            "slots": slots,
            "filename_format": fmt,
            "icon_color": row["icon_color"] or "blue",
            "is_custom": mkey not in MODULES_META,
        }
    return merged


def _slugify_module_key(raw: str) -> str:
    """Create a safe lowercase module key slug from user input."""
    slug = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    return slug[:32] or f"modul-{uuid.uuid4().hex[:6]}"


@app.route("/")
@login_required
def index():
    user = current_user()
    if not user:
        session.clear()
        return redirect(url_for("login"))
    return render_template("index.html", user=user, modules=get_all_modules_meta())


@app.route("/login", methods=["GET", "POST"])
@csrf_protect
def login():
    if session.get("user_id"):
        return redirect(url_for("index"))

    error = None
    success = request.args.get("reset")
    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip().lower()
        password = request.form.get("password") or ""
        if not identifier or not password:
            error = "Email/Username dan Password wajib diisi."
        else:
            with get_db() as conn:
                if _is_rate_limited(conn, identifier):
                    return render_template(
                        "login.html",
                        error="Terlalu banyak percobaan gagal. Coba lagi dalam 15 menit.",
                    ), 429
                user = conn.execute(
                    "SELECT * FROM users WHERE lower(username) = ? OR lower(email) = ?",
                    (identifier, identifier),
                ).fetchone()
                if user and user["password_usable"] and security.verify_password(user["password_hash"], password):
                    # Upgrade transparan: hash lama (scrypt) -> Argon2id.
                    if security.is_legacy_hash(user["password_hash"]):
                        conn.execute(
                            "UPDATE users SET password_hash = ? WHERE id = ?",
                            (security.hash_password(password), user["id"]),
                        )
                    security.clear_attempts(conn, request.remote_addr or "unknown", identifier)
                    if user["mfa_enabled"]:
                        # Langkah kedua: kode 6 digit TOTP (bukan langsung login).
                        session["pending_mfa_user_id"] = user["id"]
                        session.pop("mfa_failures", None)
                        return redirect(url_for("login_mfa"))
                    session["user_id"] = user["id"]
                    session["username"] = user["username"]
                    session["full_name"] = user["full_name"]
                    return redirect(url_for("index"))
                security.record_failed_attempt(conn, request.remote_addr or "unknown", identifier)
            error = "Username atau kata sandi salah."

    return render_template(
        "login.html",
        error=error,
        success=success,
        google_login_enabled=security.google_oauth_configured(),
    )


@app.route("/login/mfa", methods=["GET", "POST"])
@csrf_protect
def login_mfa():
    """Langkah kedua login untuk akun dengan MFA aktif: kode 6 digit TOTP."""
    pending_id = session.get("pending_mfa_user_id")
    if not pending_id:
        return redirect(url_for("login"))
    error = None
    if request.method == "POST":
        code = (request.form.get("code") or "").strip()
        failures = int(session.get("mfa_failures") or 0)
        with get_db() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE id = ?", (pending_id,)
            ).fetchone()
        if not user or not user["mfa_enabled"]:
            session.pop("pending_mfa_user_id", None)
            return redirect(url_for("login"))
        if security.totp_verify(user["mfa_secret"], code):
            session.pop("pending_mfa_user_id", None)
            session.pop("mfa_failures", None)
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["full_name"] = user["full_name"]
            return redirect(url_for("index"))
        failures += 1
        session["mfa_failures"] = failures
        if failures >= 5:
            session.pop("pending_mfa_user_id", None)
            session.pop("mfa_failures", None)
            return render_template(
                "login.html",
                error="Terlalu banyak kode salah. Silakan login ulang dari awal.",
                google_login_enabled=security.google_oauth_configured(),
            ), 429
        error = "Kode verifikasi salah. Coba lagi."
    return render_template("login_mfa.html", error=error)


@app.route("/signup", methods=["GET", "POST"])
@csrf_protect
def signup():
    if session.get("user_id"):
        return redirect(url_for("index"))

    error = None
    form_data = {"full_name": "", "username": ""}
    if request.method == "POST":
        # Anti-bot honeypot check
        honeypot = (request.form.get("website") or "").strip()
        if honeypot:
            return render_template(
                "signup.html",
                error="Permintaan tidak valid terdeteksi.",
                form_data=form_data,
            ), 400

        full_name = (request.form.get("full_name") or "").strip()
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        form_data = {"full_name": full_name, "username": username}

        if not full_name:
            error = "Nama Lengkap wajib diisi."
        elif not re.fullmatch(r"[a-z0-9]{3,30}", username):
            error = "Username harus 3-30 karakter huruf kecil & angka tanpa spasi."
        elif len(password) < 5:
            error = "Kata sandi minimal 5 karakter."
        elif password != confirm_password:
            error = "Konfirmasi kata sandi tidak cocok."
        else:
            with get_db() as conn:
                existing = conn.execute(
                    "SELECT id FROM users WHERE username = ?", (username,)
                ).fetchone()
                if existing:
                    error = "Username sudah terdaftar. Silakan pilih username lain."
                else:
                    cur = conn.execute(
                        "INSERT INTO users (full_name, username, password_hash) VALUES (?, ?, ?)",
                        (full_name, username, security.hash_password(password)),
                    )
                    session["user_id"] = cur.lastrowid
                    session["username"] = username
                    session["full_name"] = full_name
                    return redirect(url_for("index"))

    return render_template("signup.html", error=error, form_data=form_data)


@app.route("/forgot-password", methods=["GET", "POST"])
@csrf_protect
def forgot_password():
    """Reset password lewat email (menggantikan flow lama username+nama
    lengkap yang dihapus karena siapa pun yang tahu keduanya bisa mengambil
    alih akun). Selalu tampilkan pesan yang sama — jangan bocorkan apakah
    email terdaftar atau tidak."""
    error = None
    sent = False
    if request.method == "POST":
        honeypot = (request.form.get("website") or "").strip()
        if honeypot:
            return render_template("forgot_password.html", error="Permintaan ditolak."), 400

        email = (request.form.get("email") or "").strip().lower()
        if not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            error = "Masukkan alamat email yang valid."
        else:
            with get_db() as conn:
                if _is_rate_limited(conn, email):
                    return render_template(
                        "forgot_password.html",
                        error="Terlalu banyak permintaan reset. Coba lagi dalam 15 menit.",
                    ), 429
                # Setiap permintaan dihitung untuk rate limit (keberadaan akun
                # tetap dirahasiakan), tapi token hanya dibuat kalau ada user
                # dengan email itu dan password-nya masih bisa dipakai.
                security.record_failed_attempt(conn, request.remote_addr or "unknown", email)
                user = conn.execute(
                    "SELECT id FROM users WHERE lower(email) = ? AND password_usable = 1",
                    (email,),
                ).fetchone()
                if user and security.smtp_configured():
                    token = security.create_reset_token(conn, user["id"])
                    reset_url = url_for("reset_password", token=token, _external=True)
                    try:
                        security.send_reset_email(email, reset_url)
                    except Exception:
                        # Email gagal terkirim: token tetap dibuat tapi user
                        # tidak bisa menggunakannya tanpa link — jangan bocorkan.
                        pass
                elif user and not security.smtp_configured():
                    error = (
                        "Reset lewat email belum dikonfigurasi di server ini. "
                        "Silakan hubungi admin LabCraft."
                    )
                    return render_template("forgot_password.html", error=error)
            if not error:
                sent = True

    return render_template("forgot_password.html", error=error, sent=sent)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
@csrf_protect
def reset_password(token):
    """Halaman ganti password baru dari link email. Token: hash SHA-256 di DB,
    berlaku 1 jam, sekali pakai."""
    error = None
    with get_db() as conn:
        user_id = security.find_reset_token_user(conn, token)
    if not user_id:
        return render_template(
            "reset_password.html",
            error="Link reset tidak valid atau sudah kedaluwarsa. Minta link baru di halaman Lupa Password.",
            valid=False,
        ), 400

    if request.method == "POST":
        new_password = request.form.get("new_password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        if len(new_password) < 5:
            error = "Kata sandi baru minimal 5 karakter."
        elif new_password != confirm_password:
            error = "Konfirmasi kata sandi baru tidak cocok."
        else:
            with get_db() as conn:
                # Cek ulang token (bisa saja dipakai bersamaan dari tab lain).
                if security.find_reset_token_user(conn, token) != user_id:
                    return render_template(
                        "reset_password.html",
                        error="Link reset sudah dipakai atau kedaluwarsa.",
                        valid=False,
                    ), 400
                conn.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (security.hash_password(new_password), user_id),
                )
                security.consume_reset_token(conn, token)
            return redirect(url_for("login", reset="1"))

    return render_template("reset_password.html", error=error, valid=True, token=token)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def _google_redirect_uri() -> str:
    """Redirect URI OAuth Google. Bisa di-override via env GOOGLE_REDIRECT_URI
    (berguna kalau di belakang proxy). URL ini harus didaftarkan di Google
    Cloud Console sebagai Authorized redirect URI."""
    override = (os.environ.get("GOOGLE_REDIRECT_URI") or "").strip()
    if override:
        return override
    return url_for("google_callback", _external=True)


@app.route("/auth/google")
def google_login():
    """Mulai login Google UAD (Authorization Code flow)."""
    if session.get("user_id"):
        return redirect(url_for("index"))
    if not security.google_oauth_configured():
        return redirect(url_for("login"))
    state = secrets.token_urlsafe(24)
    session["google_oauth_state"] = state
    return redirect(security.google_auth_url(_google_redirect_uri(), state))


@app.route("/auth/google/callback")
def google_callback():
    """Callback OAuth Google: verifikasi state + ID token, lalu hubungkan
    atau buat akun. HANYA @webmail.uad.ac.id yang diterima."""
    if session.get("user_id"):
        return redirect(url_for("index"))
    error = None
    expected_state = session.pop("google_oauth_state", None)
    state = request.args.get("state") or ""
    code = request.args.get("code") or ""
    if request.args.get("error"):
        error = "Login Google dibatalkan."
    elif not expected_state or not state or not hmac.compare_digest(state, expected_state):
        error = "Sesi login Google tidak valid. Coba lagi dari halaman login."
    elif not code:
        error = "Kode login Google tidak diterima."
    if error:
        return render_template(
            "login.html",
            error=error,
            google_login_enabled=security.google_oauth_configured(),
        ), 400

    try:
        tokens = security.google_exchange_code(code, _google_redirect_uri())
        id_token = tokens.get("id_token") or ""
        if not id_token:
            raise ValueError("Google tidak mengembalikan ID token.")
        info = security.google_verify_id_token(id_token)
    except Exception as err:
        return render_template(
            "login.html",
            error=f"Login Google gagal: {err}",
            google_login_enabled=security.google_oauth_configured(),
        ), 400

    email = info["email"]
    google_sub = info["sub"]
    display_name = info["name"] or email.split("@")[0]
    with get_db() as conn:
        # 1) Akun yang sudah terhubung Google sebelumnya.
        user = conn.execute(
            "SELECT * FROM users WHERE google_sub = ?", (google_sub,)
        ).fetchone()
        if not user:
            # 2) Akun password yang emailnya sama -> hubungkan (linking).
            user = conn.execute(
                "SELECT * FROM users WHERE lower(email) = ?", (email,)
            ).fetchone()
            if user:
                conn.execute(
                    "UPDATE users SET google_sub = ? WHERE id = ?",
                    (google_sub, user["id"]),
                )
        if not user:
            # 3) Akun baru dari Google: username dari prefix email, password
            # acak yang tidak bisa dipakai (login hanya lewat Google).
            base_username = re.sub(r"[^a-z0-9]", "", email.split("@")[0].lower())[:30] or "uad"
            username = base_username
            suffix = 1
            while conn.execute(
                "SELECT id FROM users WHERE username = ?", (username,)
            ).fetchone():
                suffix += 1
                username = f"{base_username[:26]}{suffix}"
            cur = conn.execute(
                "INSERT INTO users (full_name, username, email, google_sub, password_hash, password_usable) "
                "VALUES (?, ?, ?, ?, ?, 0)",
                (
                    display_name,
                    username,
                    email,
                    google_sub,
                    security.make_unusable_password_hash(),
                ),
            )
            user = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()

        # NIM otomatis dari akun UAD: prefix email @webmail.uad.ac.id
        # adalah NIM (mis. 2500018085@webmail.uad.ac.id -> 2500018085).
        # Isi hanya kalau NIM masih kosong, biar tidak menimpa NIM yang
        # sudah diisi manual. Berlaku untuk ketiga jalur di atas
        # (akun Google lama, akun password yang ditautkan, akun baru).
        if not (user["nim"] or "").strip():
            nim_guess = email.split("@")[0].strip()
            if email.lower().endswith("@webmail.uad.ac.id") and nim_guess.isdigit():
                conn.execute(
                    "UPDATE users SET nim = ? WHERE id = ?",
                    (nim_guess, user["id"]),
                )

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["full_name"] = user["full_name"]
    return redirect(url_for("index"))


@app.route("/privacy")
def privacy():
    return render_template("legal.html", page="privacy")


@app.route("/terms")
def terms():
    return render_template("legal.html", page="terms")


@app.route("/about-account")
def about_account():
    return render_template("legal.html", page="about-account")


@app.route("/api/ai/generate", methods=["POST"])
@login_required
@csrf_protect
def api_ai_generate():
    user = current_user()
    user_api_key = ((user or {}).get("gemini_api_key") or "").strip()
    if not user_api_key:
        return jsonify({
            "error": "API Key Gemini belum diatur. Silakan isi API Key Gemini di menu Profil Anda terlebih dahulu."
        }), 400

    data = request.get_json(silent=True) or {}
    # Validasi upload di API boundary: tolak file bukan-gambar / terlalu besar
    # sebelum diteruskan ke Gemini.
    try:
        security.validate_image_lists(data)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    all_modules = get_all_modules_meta()
    module_key = data.get("moduleKey", "kdjk")
    meta = all_modules.get(module_key, all_modules["kdjk"])
    payload = {
        **data,
        "apiKey": user_api_key,
        "moduleName": meta["name"],
        "moduleTools": meta["tools"],
    }

    if data.get("stream"):
        q: queue.Queue = queue.Queue()

        def worker():
            try:
                q.put({"type": "progress", "percent": 15, "message": "Mengunggah foto & data…"})
                result = generate_report_ai_content(
                    payload,
                    progress_cb=lambda pct, msg: q.put({"type": "progress", "percent": pct, "message": msg}),
                )
                q.put({"type": "result", "percent": 100, "message": "Selesai", "data": result})
            except Exception as err:
                q.put({"type": "error", "error": str(err)})

        threading.Thread(target=worker, daemon=True).start()

        def generate_ndjson():
            while True:
                item = q.get()
                yield json.dumps(item, ensure_ascii=False) + "\n"
                if item.get("type") in ("result", "error"):
                    break

        resp = Response(stream_with_context(generate_ndjson()), mimetype="application/x-ndjson")
        # Jangan biarkan nginx menahan potongan kecil stream sampai respons selesai.
        resp.headers["X-Accel-Buffering"] = "no"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    try:
        result = generate_report_ai_content(payload)
        return jsonify(result)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except Exception as err:
        return jsonify({"error": f"Gagal generate AI: {err}"}), 502


_MILO_CHAT_FALLBACK = (
    "Milo lagi nggak bisa jawab sekarang, coba lagi sebentar lagi "
    "atau chat Anca di WhatsApp lewat menu bantuan ya."
)


@app.route("/api/milo/chat", methods=["POST"])
@login_required
@csrf_protect
def api_milo_chat():
    """Chat bantuan Tanya Milo: jawaban singkat dari Gemini soal LabCraft."""
    user = current_user()
    if not user:
        return jsonify({"error": "Sesi berakhir. Silakan login kembali."}), 401
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Pesan kosong."}), 400
    if len(message) > 500:
        return jsonify({"error": "Pesan maksimal 500 karakter."}), 400
    with get_db() as conn:
        if not security.milo_chat_allowed(conn, user["id"]):
            return (
                jsonify(
                    {
                        "error": "Kamu sudah mengirim 20 pesan dalam sejam terakhir. "
                        "Tunggu sebentar lalu coba lagi, atau chat Anca di WhatsApp."
                    }
                ),
                429,
            )
        security.milo_chat_record(conn, user["id"])
    try:
        reply = chat_reply(message)
    except Exception:
        # Jangan log isi pesan / detail error (bisa mengandung data sensitif).
        app.logger.warning("Milo chat gagal untuk user_id=%s", user["id"])
        return jsonify({"reply": _MILO_CHAT_FALLBACK})
    return jsonify({"reply": reply})


@app.route("/api/generate", methods=["POST"])
@login_required
@csrf_protect
def api_generate():
    data = request.get_json(silent=True) or {}
    # Validasi upload di API boundary sebelum membangun .docx.
    try:
        security.validate_image_lists(data)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    all_modules = get_all_modules_meta()
    module_key = data.get("moduleKey", "kdjk")
    if module_key not in all_modules:
        return jsonify({"error": "Modul tidak valid."}), 400
    module_meta = all_modules[module_key]

    nim = (data.get("nim") or "").strip()
    student_name = (data.get("studentName") or "").strip()
    meeting_number = int(data.get("meetingNumber") or 1)
    class_name = (data.get("className") or "").strip()
    topic_title = (data.get("topicTitle") or "").strip()
    pj_assistant = (data.get("pjAssistant") or "").strip()

    if not nim or not student_name or not class_name or not topic_title:
        return jsonify({"error": "Data profil praktikum belum lengkap."}), 400

    if module_meta["needs_pj"] and not pj_assistant:
        return jsonify({"error": "Nama PJ Asisten Praktikum wajib diisi untuk modul ini."}), 400

    official_filename = build_official_filename(
        module_key=module_key,
        nim=nim,
        student_name=student_name,
        meeting_number=meeting_number,
        pj_assistant=pj_assistant,
        day_name=(data.get("dayName") or "").strip(),
        exec_time=(data.get("execTime") or "").strip(),
        filename_format=module_meta.get("filename_format", ""),
        module_short=module_meta.get("short", ""),
    )

    unique_storage_name = f"{uuid.uuid4().hex}_{official_filename}"
    output_path = os.path.join(GENERATED_DIR, unique_storage_name)

    try:
        generate_report_docx({**data, "moduleMeta": module_meta}, output_path)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    review_text = (data.get("reviewText") or "").strip()
    word_count = len(review_text.split()) if review_text else 0

    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO reports (
                user_id, module_key, module_name, nim, student_name,
                meeting_number, class_name, topic_title, pj_assistant,
                filename, file_path, word_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session["user_id"],
                module_key,
                module_meta["name"],
                nim,
                student_name,
                meeting_number,
                class_name,
                topic_title,
                pj_assistant,
                official_filename,
                unique_storage_name,
                word_count,
            ),
        )
        report_id = cur.lastrowid

    return jsonify(
        {
            "reportId": report_id,
            "filename": official_filename,
            "downloadUrl": url_for("api_download_report", report_id=report_id),
        }
    )


@app.route("/api/reports", methods=["GET"])
@login_required
def api_reports():
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, module_key, module_name, nim, student_name,
                   meeting_number, class_name, topic_title, filename,
                   word_count, created_at
            FROM reports
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 100
            """,
            (session["user_id"],),
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        item["downloadUrl"] = url_for("api_download_report", report_id=r["id"])
        items.append(item)
    return jsonify({"reports": items})


@app.route("/api/profile/update", methods=["POST"])
@login_required
@csrf_protect
def api_profile_update():
    data = request.get_json(silent=True) or {}
    new_full_name = (data.get("fullName") or "").strip()
    new_username = (data.get("username") or "").strip().lower()
    new_nim = (data.get("nim") or "").strip()
    new_email = (data.get("email") or "").strip().lower()
    has_gemini_field = "geminiApiKey" in data
    new_gemini_key = (data.get("geminiApiKey") or "").strip()
    current_password = data.get("currentPassword") or ""
    new_password = data.get("newPassword") or ""

    if not new_username or len(new_username) < 3:
        return jsonify({"error": "Username minimal 3 karakter."}), 400
    if not re.match(r"^[a-z0-9_.-]+$", new_username):
        return jsonify({"error": "Username hanya boleh berisi huruf, angka, titik, garis bawah, atau strip."}), 400
    if new_email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", new_email):
        return jsonify({"error": "Alamat email tidak valid."}), 400

    uid = session["user_id"]
    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if not user:
            return jsonify({"error": "Pengguna tidak ditemukan."}), 404

        conflict = conn.execute(
            "SELECT id FROM users WHERE lower(username) = ? AND id != ?",
            (new_username, uid),
        ).fetchone()
        if conflict:
            return jsonify({"error": "Username sudah digunakan akun lain."}), 409
        if new_email:
            email_conflict = conn.execute(
                "SELECT id FROM users WHERE lower(email) = ? AND email != '' AND id != ?",
                (new_email, uid),
            ).fetchone()
            if email_conflict:
                return jsonify({"error": "Email sudah digunakan akun lain."}), 409

        final_full_name = new_full_name or user["full_name"]
        final_hash = user["password_hash"]
        final_gemini_key = new_gemini_key if has_gemini_field else (user["gemini_api_key"] or "")
        final_email = new_email if new_email else (user["email"] or "")

        if new_password:
            if not current_password:
                return jsonify({"error": "Masukkan kata sandi saat ini untuk mengganti kata sandi."}), 400
            if not security.verify_password(user["password_hash"], current_password):
                return jsonify({"error": "Kata sandi saat ini salah."}), 400
            if len(new_password) < 6:
                return jsonify({"error": "Kata sandi baru minimal 6 karakter."}), 400
            final_hash = security.hash_password(new_password)

        conn.execute(
            "UPDATE users SET full_name = ?, username = ?, nim = ?, email = ?, gemini_api_key = ?, password_hash = ? WHERE id = ?",
            (final_full_name, new_username, new_nim, final_email, final_gemini_key, final_hash, uid),
        )

    session["username"] = new_username
    session["full_name"] = final_full_name
    return jsonify(
        {
            "ok": True,
            "username": new_username,
            "fullName": final_full_name,
            "nim": new_nim,
            "email": final_email,
            "hasGeminiKey": bool(final_gemini_key),
            "message": "Profil berhasil diperbarui.",
        }
    )


@app.route("/api/mfa/status", methods=["GET"])
@login_required
def api_mfa_status():
    user = current_user()
    return jsonify({"enabled": bool((user or {}).get("mfa_enabled"))})


@app.route("/api/mfa/setup", methods=["POST"])
@login_required
@csrf_protect
def api_mfa_setup():
    """Mulai setup TOTP: buat secret baru, simpan sementara di sesi (belum
    aktif), kembalikan QR code + kunci manual untuk discan di aplikasi
    authenticator."""
    user = current_user()
    if not user:
        return jsonify({"error": "Pengguna tidak ditemukan."}), 404
    if user.get("mfa_enabled"):
        return jsonify({"error": "MFA sudah aktif di akun ini."}), 400
    secret = security.new_totp_secret()
    session["pending_mfa_secret"] = secret
    label = user["email"] or user["username"]
    return jsonify(
        {
            "secret": secret,
            "qrDataUri": security.totp_qr_data_uri(secret, label),
            "provisioningUri": security.totp_provisioning_uri(secret, label),
        }
    )


@app.route("/api/mfa/enable", methods=["POST"])
@login_required
@csrf_protect
def api_mfa_enable():
    """Aktifkan MFA setelah user membuktikan kode 6 digit yang benar."""
    secret = session.get("pending_mfa_secret")
    if not secret:
        return jsonify({"error": "Mulai setup MFA dulu (minta QR code)."}), 400
    data = request.get_json(silent=True) or {}
    code = str(data.get("code") or "")
    if not security.totp_verify(secret, code):
        return jsonify({"error": "Kode verifikasi salah. Coba lagi."}), 400
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET mfa_secret = ?, mfa_enabled = 1 WHERE id = ?",
            (secret, session["user_id"]),
        )
    session.pop("pending_mfa_secret", None)
    return jsonify({"ok": True, "message": "MFA berhasil diaktifkan."})


@app.route("/api/mfa/disable", methods=["POST"])
@login_required
@csrf_protect
def api_mfa_disable():
    """Nonaktifkan MFA — wajib memasukkan kata sandi saat ini."""
    data = request.get_json(silent=True) or {}
    password = str(data.get("password") or "")
    with get_db() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if not user:
            return jsonify({"error": "Pengguna tidak ditemukan."}), 404
        if not user["password_usable"] or not security.verify_password(user["password_hash"], password):
            return jsonify({"error": "Kata sandi salah."}), 400
        conn.execute(
            "UPDATE users SET mfa_secret = '', mfa_enabled = 0 WHERE id = ?",
            (session["user_id"],),
        )
    return jsonify({"ok": True, "message": "MFA berhasil dinonaktifkan."})


@app.route("/api/reports/<int:report_id>/download", methods=["GET"])
@login_required
def api_download_report(report_id: int):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM reports WHERE id = ? AND user_id = ?",
            (report_id, session["user_id"]),
        ).fetchone()
    if not row:
        return jsonify({"error": "Laporan tidak ditemukan."}), 404

    full_path = os.path.join(GENERATED_DIR, row["file_path"])
    if not os.path.exists(full_path):
        return jsonify({"error": "File laporan sudah tidak tersedia di server."}), 404

    return send_file(
        full_path,
        as_attachment=True,
        download_name=row["filename"],
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@app.route("/admin", methods=["GET"])
def admin_page():
    unlocked = bool(session.get("admin_unlocked"))
    return render_template("admin.html", unlocked=unlocked)


@app.route("/api/admin/auth", methods=["POST"])
@csrf_protect
def api_admin_auth():
    client_ip = request.remote_addr or "unknown"
    now = time.time()
    recent_fails = [t for t in _ADMIN_FAILS.get(client_ip, []) if now - t < 60.0]
    _ADMIN_FAILS[client_ip] = recent_fails
    if len(recent_fails) >= 5:
        return jsonify({"error": "Terlalu banyak percobaan gagal. Coba lagi dalam 1 menit."}), 429

    data = request.get_json(silent=True) or {}
    password = str(data.get("password") or "")
    if password and hmac.compare_digest(password, ADMIN_PASSWORD):
        _ADMIN_FAILS.pop(client_ip, None)
        session["admin_unlocked"] = True
        return jsonify({"ok": True})

    recent_fails.append(now)
    _ADMIN_FAILS[client_ip] = recent_fails
    return jsonify({"error": "Kata sandi admin salah."}), 401


@app.route("/api/admin/logout", methods=["POST"])
@csrf_protect
def api_admin_logout():
    session.pop("admin_unlocked", None)
    return jsonify({"ok": True})


@app.route("/api/admin/stats", methods=["GET"])
def api_admin_stats():
    if not session.get("admin_unlocked"):
        return jsonify({"error": "Akses admin terkunci."}), 401

    with get_db() as conn:
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_reports = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
        by_module = conn.execute(
            "SELECT module_key, module_name, COUNT(*) AS count FROM reports GROUP BY module_key, module_name ORDER BY count DESC"
        ).fetchall()
        daily_rows = conn.execute(
            """
            SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS count
            FROM reports
            WHERE substr(created_at, 1, 10) >= date('now', 'localtime', '-13 days')
            GROUP BY day
            ORDER BY day ASC
            """
        ).fetchall()
        by_class = conn.execute(
            "SELECT class_name, COUNT(*) AS count FROM reports GROUP BY class_name ORDER BY count DESC LIMIT 8"
        ).fetchall()
        recent_users = conn.execute(
            "SELECT id, full_name, username, created_at FROM users ORDER BY id DESC LIMIT 15"
        ).fetchall()
        recent_reports = conn.execute(
            """
            SELECT r.id, r.module_name, r.nim, r.student_name, r.meeting_number,
                   r.filename, r.word_count, r.created_at, u.username
            FROM reports r
            JOIN users u ON u.id = r.user_id
            ORDER BY r.id DESC
            LIMIT 20
            """
        ).fetchall()

    daily_map = {r["day"]: r["count"] for r in daily_rows}
    today = date.today()
    daily_reports = []
    for offset in range(13, -1, -1):
        d = today - timedelta(days=offset)
        iso = d.isoformat()
        daily_reports.append({
            "date": iso,
            "label": d.strftime("%d/%m"),
            "count": int(daily_map.get(iso, 0)),
        })

    return jsonify(
        {
            "totalUsers": total_users,
            "totalReports": total_reports,
            "byModule": [dict(r) for r in by_module],
            "dailyReports": daily_reports,
            "byClass": [dict(r) for r in by_class],
            "recentUsers": [dict(r) for r in recent_users],
            "recentReports": [dict(r) for r in recent_reports],
        }
    )


@app.route("/api/admin/modules", methods=["GET"])
def api_admin_list_modules():
    if not session.get("admin_unlocked"):
        return jsonify({"error": "Akses admin terkunci."}), 401
    all_modules = get_all_modules_meta()
    items = [{"module_key": k, **v} for k, v in all_modules.items()]
    return jsonify({"modules": items})


def _parse_module_payload(data: dict):
    """Validate and normalize add/edit module request JSON."""
    name = (data.get("name") or "").strip()
    short = (data.get("short") or "").strip() or name
    tools = (data.get("tools") or "").strip() or "VS Code"
    needs_pj = bool(data.get("needsPj"))
    icon_color = (data.get("iconColor") or "blue").strip().lower()
    if icon_color not in {"blue", "indigo", "sky", "amber"}:
        icon_color = "blue"

    raw_topics = data.get("topics") or []
    if isinstance(raw_topics, str):
        topics = [line.strip() for line in raw_topics.splitlines() if line.strip()]
    elif isinstance(raw_topics, list):
        topics = [str(t).strip() for t in raw_topics if str(t).strip()]
    else:
        topics = []

    slots = _normalize_slots(data.get("slots"))

    if not name:
        return None, "Nama modul wajib diisi."
    if not topics:
        return None, "Minimal isi 1 judul materi pertemuan."
    if not slots:
        return None, "Pilih minimal 1 hari dan isi jam pelaksanaan praktikum."

    meetings = max(len(topics), int(data.get("meetings") or len(topics)))
    meetings = min(30, max(1, meetings))
    filename_format = (data.get("filenameFormat") or "").strip() or "{nim}_{nama}_{pertemuan}_{short}.docx"
    if not filename_format.lower().endswith(".docx"):
        filename_format += ".docx"
    return {
        "name": name,
        "short": short,
        "meetings": meetings,
        "tools": tools,
        "needs_pj": needs_pj,
        "topics": topics,
        "slots": slots,
        "filename_format": filename_format,
        "icon_color": icon_color,
    }, None


def _upsert_module_row(module_key: str, parsed: dict) -> None:
    """Insert or update a module configuration in custom_modules."""
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO custom_modules (module_key, name, short, meetings, tools, needs_pj, topics_json, slots_json, filename_format, icon_color)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(module_key) DO UPDATE SET
                name = excluded.name,
                short = excluded.short,
                meetings = excluded.meetings,
                tools = excluded.tools,
                needs_pj = excluded.needs_pj,
                topics_json = excluded.topics_json,
                slots_json = excluded.slots_json,
                filename_format = excluded.filename_format,
                icon_color = excluded.icon_color
            """,
            (
                module_key,
                parsed["name"],
                parsed["short"],
                parsed["meetings"],
                parsed["tools"],
                1 if parsed["needs_pj"] else 0,
                json.dumps(parsed["topics"], ensure_ascii=False),
                json.dumps(parsed["slots"], ensure_ascii=False),
                parsed["filename_format"],
                parsed["icon_color"],
            ),
        )


@app.route("/api/admin/modules", methods=["POST"])
@csrf_protect
def api_admin_add_module():
    if not session.get("admin_unlocked"):
        return jsonify({"error": "Akses admin terkunci."}), 401

    data = request.get_json(silent=True) or {}
    parsed, err = _parse_module_payload(data)
    if err:
        return jsonify({"error": err}), 400

    raw_key = (data.get("moduleKey") or parsed["short"] or parsed["name"]).strip()
    module_key = _slugify_module_key(raw_key)

    existing = get_all_modules_meta()
    if module_key in existing:
        return jsonify({"error": f"Kode modul '{module_key}' sudah digunakan. Gunakan kode lain."}), 409

    _upsert_module_row(module_key, parsed)
    return jsonify({"ok": True, "module": {"module_key": module_key, **parsed, "is_custom": True}}), 201


@app.route("/api/admin/modules/<module_key>", methods=["PUT"])
@csrf_protect
def api_admin_update_module(module_key):
    if not session.get("admin_unlocked"):
        return jsonify({"error": "Akses admin terkunci."}), 401

    existing = get_all_modules_meta()
    if module_key not in existing:
        return jsonify({"error": "Modul tidak ditemukan."}), 404

    data = request.get_json(silent=True) or {}
    parsed, err = _parse_module_payload(data)
    if err:
        return jsonify({"error": err}), 400

    _upsert_module_row(module_key, parsed)
    return jsonify({
        "ok": True,
        "module": {"module_key": module_key, **parsed, "is_custom": module_key not in MODULES_META},
    })


@app.route("/api/admin/modules/<module_key>", methods=["DELETE"])
@csrf_protect
def api_admin_delete_module(module_key):
    if not session.get("admin_unlocked"):
        return jsonify({"error": "Akses admin terkunci."}), 401
    if module_key in MODULES_META:
        return jsonify({"error": "Modul bawaan tidak dapat dihapus."}), 400
    with get_db() as conn:
        cur = conn.execute("DELETE FROM custom_modules WHERE module_key = ?", (module_key,))
    if cur.rowcount == 0:
        return jsonify({"error": "Modul tidak ditemukan."}), 404
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
