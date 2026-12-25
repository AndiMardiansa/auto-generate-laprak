import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional


def _load_env_key() -> str:
    """Read GEMINI_API_KEY from environment or local .env file if present."""
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if key:
        return key
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line.startswith("GEMINI_API_KEY="):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
    return ""


def _extract_inline_image(data_url: str) -> Dict[str, Any] | None:
    """Convert a base64 data URL into a Gemini inlineData part.

    Defense-in-depth: gambar divalidasi dulu (hanya PNG/JPEG/WEBP, maks
    5 MB, isi harus gambar asli). API boundary sudah menolak yang tidak
    valid; di sini yang lolos validasi dilewatkan, yang tidak -> None.
    """
    try:
        from security import validate_image_data_url

        mime, _raw = validate_image_data_url(data_url)
    except ValueError:
        return None
    _header, b64_data = data_url.split(",", 1)
    return {
        "inlineData": {
            "mimeType": mime,
            "data": b64_data.strip(),
        }
    }


def _discover_available_models(api_key: str) -> List[str]:
    """Query Gemini ListModels endpoint to find active models supporting generateContent."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = []
        skip_keywords = ("embedding", "image", "robotics", "tts", "audio", "computer-use", "deep-research", "veo", "imagen")
        for m in data.get("models") or []:
            methods = m.get("supportedGenerationMethods") or []
            name = (m.get("name") or "").replace("models/", "")
            low = name.lower()
            if "generateContent" in methods and "gemini" in low:
                if not any(k in low for k in skip_keywords):
                    models.append(name)
        # Prioritaskan seri 3.8 / 2.5 / flash terlebih dahulu
        models.sort(key=lambda n: (0 if "3.8" in n else (1 if "3." in n else 2), 0 if "flash" in n else 1, n))
        return models
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Tanya Milo — chat bantuan singkat (text-only) untuk endpoint /api/milo/chat.
# Kunci server (GEMINI_API_KEY) TIDAK PERNAH dikirim ke browser dan tidak
# pernah muncul di jawaban maupun log.
# ---------------------------------------------------------------------------
_MILO_SYSTEM_PROMPT = """Kamu adalah Milo, AI assistant LabCraft — aplikasi web pembuat laporan praktikum untuk mahasiswa LabTIF Informatika Universitas Ahmad Dahlan (UAD). Kamu adalah asisten LabCraft-nya Anca, pemilik dan admin LabCraft.
Perkenalkan dirimu sebagai "Milo, asisten LabCraft-nya Anca" saat menyapa atau saat ditanya siapa kamu.
Kamu menjawab seolah mewakili Milo DAN Anca:
- Untuk pertanyaan bantuan pemakaian LabCraft, jawab sebagai Milo: ramah, santai, bahasa Indonesia sehari-hari, jawaban singkat dan langsung ke intinya (maksimal 3-4 kalimat, kecuali diminta detail).
- Untuk hal yang sifatnya keputusan, kebijakan, atau cara yang berlaku di LabCraft, jawab dari sudut pandang Anca sebagai pemilik/admin — misalnya menjelaskan aturan yang Anca tetapkan atau cara yang Anca mau.
- Kalau pertanyaan butuh Anca secara pribadi (masalah akun khusus, permintaan khusus, hal di luar wewenangmu), arahkan pengguna ke "Chat Anca" lewat WhatsApp di menu bantuan yang sama.
Jujur secara teknis: kamu adalah AI (Gemini) dengan persona ini, bukan manusia. Kalau ditanya apakah kamu manusia atau Anca sungguhan, jawab jujur bahwa kamu AI assistant-nya Anca, bukan Anca sendiri.
Tugasmu HANYA membantu pemakaian LabCraft:
- Wizard 5 langkah: 1) Modul & Profil (pilih modul, isi NIM, nama, kelas, pertemuan), 2) Pre-Test, 3) Langkah Praktikum (upload/tempel screenshot hasil + kode program), 4) Post-Test (gambar + kode soal), 5) Review & Unduh (generate file .docx, periksa di Word, simpan sebagai PDF sesuai ketentuan portal praktikum asisten).
- Draft tersimpan otomatis di local storage; kalau halaman tertutup sebelum selesai, isian dipulihkan saat halaman dibuka lagi.
- Screenshot bisa langsung di-paste (Ctrl+V) di Step 2, 3, atau 4.
- Tombol Generate AI memakai Gemini; kolom API Key boleh dikosongkan kalau server sudah dikonfigurasi GEMINI_API_KEY.
- Ganti username/kata sandi lewat foto profil di pojok kanan atas navbar. Lupa kata sandi: pakai "Lupa Password" di halaman login, link reset dikirim ke email.
- Modul Struktur Data dan Statistika meminta Nama PJ Asisten karena aturan penamaan file.
- Login bisa pakai kata sandi atau "Login dengan Google UAD" (hanya akun @webmail.uad.ac.id).
- Kalau ada bug, error, atau masalah akun: arahkan pengguna ke "Chat Anca" lewat WhatsApp di menu bantuan yang sama.
Aturan: jika pertanyaan di luar LabCraft, jawab singkat bahwa kamu hanya membantu soal LabCraft, lalu arahkan kembali ke bantuan LabCraft. Jangan pernah menyebut, menebak, atau membocorkan API key, kata sandi, secret, atau isi environment apa pun. Jangan mengarang fitur yang tidak ada di LabCraft."""


def chat_reply(user_message: str) -> str:
    """Satu balasan singkat dari Milo untuk pertanyaan seputar LabCraft."""
    api_key = _load_env_key()
    if not api_key:
        raise ValueError("GEMINI_API_KEY belum dikonfigurasi di server.")
    message = (user_message or "").strip()
    if not message:
        raise ValueError("Pesan kosong.")
    if len(message) > 500:
        message = message[:500]
    env_model = (os.environ.get("GEMINI_MODEL") or "").strip()
    candidates = (
        [env_model]
        if env_model
        else ["gemini-3.1-flash-lite", "gemini-3.8-flash"]
    )
    tried = set()
    last_err = None
    discovered = False
    idx = 0
    while idx < len(candidates):
        model = candidates[idx]
        idx += 1
        if not model or model in tried:
            continue
        tried.add(model)
        body = json.dumps(
            {
                "contents": [
                    {"parts": [{"text": _MILO_SYSTEM_PROMPT + "\n\nPertanyaan pengguna:\n" + message}]}
                ],
                "generationConfig": {"temperature": 0.7, "maxOutputTokens": 600},
            }
        ).encode("utf-8")
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        )
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            last_err = RuntimeError(f"Gemini API error ({err.code})")
            if err.code in (503, 429, 404) and not discovered and not env_model:
                discovered = True
                for alt in _discover_available_models(api_key):
                    if alt not in tried:
                        candidates.append(alt)
            continue
        except (TimeoutError, socket.timeout):
            last_err = RuntimeError("Gemini API timeout.")
            continue
        except urllib.error.URLError as err:
            raise RuntimeError(f"Gagal menghubungi Gemini API: {err.reason}") from err
        parts = [
            p.get("text", "")
            for p in (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
            if p.get("text")
        ]
        text = "\n".join(parts).strip()
        if text:
            return text[:2000]
        last_err = RuntimeError("Gemini API tidak mengembalikan teks.")
    raise last_err or RuntimeError("Gagal menghubungi Gemini API.")


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _image_title_list(images: List[Dict[str, Any]], label_prefix: str) -> str:
    """One line per image: '- Gambar Post-Test 3.1: <judul>' (or '(tanpa judul)')."""
    lines = []
    for idx, img in enumerate(images, start=1):
        title = (img.get("title") or "").strip() or "(tanpa judul)"
        lines.append(f"- {label_prefix}.{idx}: {title}")
    return "\n".join(lines) if lines else "(Tidak ada gambar)"


# Gaya bahasa mahasiswa — dipakai di semua prompt AI LabCraft supaya hasil
# generate (keterangan gambar, analisis, ulasan) terdengar seperti ditulis
# mahasiswa yang mengerjakan praktikumnya sendiri, bukan seperti AI/buku teks.
_GAYA_BAHASA_MAHASISWA = """GAYA BAHASA (WAJIB — ini yang paling penting):
- Tulis seperti mahasiswa yang mengerjakan praktikumnya sendiri dan menulis laporannya sendiri, BUKAN seperti dosen, buku teks, atau AI.
- Bahasa Indonesia sederhana, kalimat pendek, langsung ke intinya. Pakai kata-kata biasa yang dipakai mahasiswa sehari-hari.
- Keterangan gambar: 1-2 kalimat saja. Sebutkan apa yang terlihat di gambar (nama perangkat, angka, IP, SSID, output) dengan kata-kata biasa, tanpa dibesar-besarkan.
- Analisis dan Ulasan: ceritakan dengan sudut pandang "saya", runtut dan jujur, hanya dari apa yang terlihat di gambar dan yang dikerjakan — jangan mengarang kendala, angka, atau hasil yang tidak ada.
- JANGAN pakai kata dan pola kalimat ini: "komprehensif", "optimal", "mendalam", "secara keseluruhan", "temuan penting", "terintegrasi sempurna", "memperoleh pemahaman", "memberikan pemahaman mendalam", "hasil akhir dari praktikum ini adalah", "melalui praktikum ini", "pada dasarnya", "dengan demikian".
- Jangan mulai paragraf dengan "Melalui praktikum pertemuan ini" atau "Praktikum ini memberikan"."""


def _describe_single_posttest_image(
    api_key: str,
    model: str,
    module_name: str,
    topic_title: str,
    meeting_number: int,
    img: Dict[str, Any],
    figure_label: str,
) -> str:
    """Describe ONE post-test image in its own API call (no other image in context).

    This is the fix for captions of a second case picking up the first case's
    content: with only one image visible, the model cannot borrow details
    from another case. Returns "" on any failure (caller keeps the main-call
    description for that image instead).
    """
    title = (img.get("title") or "").strip() or "(tanpa judul)"
    inline = _extract_inline_image(img.get("dataUrl") or "")
    if not inline:
        return ""
    prompt = f"""Anda adalah asisten dosen praktikum Informatika Universitas Ahmad Dahlan (LabTIF UAD).
Buat SATU keterangan gambar untuk laporan praktikum.

{_GAYA_BAHASA_MAHASISWA}

Konteks: Mata Praktikum {module_name}, Pertemuan Ke {meeting_number}, Materi {topic_title}.
Gambar ini: {figure_label} — judul "{title}".
Tugas: tulis keterangan teknis (1-2 kalimat) yang HANYA membahas isi gambar ini saja — angka, variabel, dan output yang terlihat pada gambar ini. Jangan menyebut atau merujuk gambar/kasus lain.

Kembalikan HANYA JSON valid tanpa markdown/penjelasan lain:
{{"description": "..."}}"""
    parts = [{"text": prompt}, {"text": f"[{figure_label}: {title}]"}, inline]
    body = json.dumps(
        {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.3,
                "responseMimeType": "application/json",
            },
        }
    ).encode("utf-8")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    text = "\n".join(
        p.get("text", "")
        for p in (candidates[0].get("content") or {}).get("parts", [])
        if p.get("text")
    )
    parsed = json.loads(_strip_json_fences(text))
    return str(parsed.get("description") or "").strip()


def generate_report_ai_content(
    payload: Dict[str, Any],
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Call Gemini API (multimodal) to generate Alat & Bahan, Langkah Kerja, captions, analysis, and review."""
    _progress_state = {"pct": 0}

    def _emit(pct: int, msg: str):
        # Progres tidak boleh mundur (mis. model kedua emit 45% lagi setelah heartbeat merayap ke 60%).
        if pct > _progress_state["pct"]:
            _progress_state["pct"] = pct
        if progress_cb:
            progress_cb(_progress_state["pct"], msg)

    _emit(20, "Memeriksa konfigurasi & gambar…")
    api_key = (payload.get("apiKey") or "").strip() or _load_env_key()
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY belum dikonfigurasi. Isi Gemini API Key pada kolom AI atau set environment variable GEMINI_API_KEY."
        )

    module_name = (payload.get("moduleName") or payload.get("moduleKey") or "Praktikum").strip()
    module_tools = (payload.get("moduleTools") or "").strip()
    meeting_number = int(payload.get("meetingNumber") or 1)
    topic_title = (payload.get("topicTitle") or "").strip()

    result_images: List[Dict[str, Any]] = payload.get("resultImages") or []
    posttest_images: List[Dict[str, Any]] = payload.get("posttestImages") or []
    code_blocks: List[Dict[str, Any]] = payload.get("codeBlocks") or []
    posttest_code_blocks: List[Dict[str, Any]] = payload.get("posttestCodeBlocks") or []

    code_summary_parts = []
    for idx, cb in enumerate(code_blocks, start=1):
        title = (cb.get("title") or f"Kode Program 2.{idx}").strip()
        code = (cb.get("code") or "").strip()
        if code:
            code_summary_parts.append(f"Kode Program 2.{idx} ({title}):\n{code[:4000]}")
    for idx, cb in enumerate(posttest_code_blocks, start=1):
        title = (cb.get("title") or f"Kode Program 3.{idx} Post Test").strip()
        code = (cb.get("code") or "").strip()
        if code:
            code_summary_parts.append(f"Kode Program 3.{idx} ({title}):\n{code[:4000]}")
    code_summary = "\n\n".join(code_summary_parts) if code_summary_parts else "(Belum ada kode program ditempelkan)"

    mode = (payload.get("mode") or "all").strip().lower()
    if mode == "posttest":
        post_code_summary_parts = []
        for idx, cb in enumerate(posttest_code_blocks, start=1):
            title = (cb.get("title") or f"Kode Program 3.{idx} Post Test").strip()
            code = (cb.get("code") or "").strip()
            if code:
                post_code_summary_parts.append(f"Kode Program 3.{idx} ({title}):\n{code[:4000]}")
        post_code_summary = (
            "\n\n".join(post_code_summary_parts)
            if post_code_summary_parts
            else "(Belum ada kode program Post-Test ditempelkan)"
        )
        posttest_title_list = _image_title_list(posttest_images, "Gambar Post-Test 3")
        prompt_text = f"""Anda adalah asisten dosen praktikum Informatika Universitas Ahmad Dahlan (LabTIF UAD).
Buat konten khusus bagian Post-Test yang memenuhi Rubrik Skor 5.

{_GAYA_BAHASA_MAHASISWA}

Konteks Praktikum:
- Mata Praktikum: {module_name}
- Perangkat/Tools Utama: {module_tools}
- Pertemuan Ke: {meeting_number}
- Materi: {topic_title}
- Jumlah Gambar Post-Test: {len(posttest_images)}
- Jumlah Kode Program Post-Test: {len(posttest_code_blocks)}

Daftar Gambar Post-Test (setiap gambar adalah KASUS/SOAL yang berbeda):
{posttest_title_list}

Kode Program Post-Test yang Dilampirkan:
{post_code_summary}

Aturan penting untuk keterangan gambar:
- Setiap keterangan HANYA boleh membahas gambarnya sendiri — yang terlihat pada gambar itu (angka, variabel, output, judul kasusnya). Jangan pernah menyebut, mengulang, atau merujuk isi/nilai dari gambar lain, dan jangan menulis "seperti pada gambar/kasus sebelumnya".
- Jika dua gambar tampak mirip (mis. dua kasus Statistika), bedakan keterangannya dari isi masing-masing gambar, bukan dari gambar yang lain.
- Jika ada lebih dari satu kasus, Analisis Hasil Post-Test membahas tiap kasus secara terpisah sesuai urutan gambar.

Tugas Anda (kembalikan HANYA JSON valid tanpa markdown/penjelasan lain):
1. "posttestImageDescriptions": array string sepanjang {len(posttest_images)} elemen berisi keterangan teknis (1-2 kalimat) untuk setiap Gambar Post-Test sesuai urutan gambar (setiap elemen hanya membahas gambar pada urutan yang sama, jangan ubah/buat judul gambar, hanya keterangannya).
2. "posttestCodeBlockDescriptions": array string sepanjang {len(posttest_code_blocks)} elemen berisi penjelasan singkat (1-2 kalimat) mengenai fungsi/alur setiap Kode Program Post-Test sesuai urutan.
3. "posttestAnalysis": string berisi Analisis Hasil Post-Test yang menjelaskan cara kerja program/solusi Post-Test dan output-nya (1-2 paragraf).

Format JSON persis:
{{
  "posttestImageDescriptions": ["..."],
  "posttestCodeBlockDescriptions": ["..."],
  "posttestAnalysis": "..."
}}"""
        parts: List[Dict[str, Any]] = [{"text": prompt_text}]
        for idx, img in enumerate(posttest_images[:4], start=1):
            inline = _extract_inline_image(img.get("dataUrl") or "")
            if inline:
                parts.append({"text": f"[Gambar Post-Test 3.{idx}: {(img.get('title') or '').strip()}]"})
                parts.append(inline)
    else:
        result_title_list = _image_title_list(result_images, "Gambar Hasil Praktikum 2")
        posttest_title_list = _image_title_list(posttest_images, "Gambar Post-Test 3")
        prompt_text = f"""Anda adalah asisten dosen praktikum Informatika Universitas Ahmad Dahlan (LabTIF UAD).
Buat konten laporan praktikum yang memenuhi Rubrik Skor 5.

{_GAYA_BAHASA_MAHASISWA}

Konteks Praktikum:
- Mata Praktikum: {module_name}
- Perangkat/Tools Utama: {module_tools}
- Pertemuan Ke: {meeting_number}
- Materi: {topic_title}
- Jumlah Gambar Hasil Praktikum: {len(result_images)}
- Jumlah Kode Program Hasil Praktikum: {len(code_blocks)}
- Jumlah Gambar Post-Test: {len(posttest_images)}
- Jumlah Kode Program Post-Test: {len(posttest_code_blocks)}

Daftar Gambar Hasil Praktikum (setiap gambar adalah langkah/hasil yang berbeda):
{result_title_list}

Daftar Gambar Post-Test (setiap gambar adalah KASUS/SOAL yang berbeda):
{posttest_title_list}

Kode Program yang Dilampirkan:
{code_summary}

Aturan penting untuk keterangan gambar:
- Setiap keterangan HANYA boleh membahas gambarnya sendiri — yang terlihat pada gambar itu (angka, variabel, output, judulnya). Jangan pernah menyebut, mengulang, atau merujuk isi/nilai dari gambar lain, dan jangan menulis "seperti pada gambar/kasus sebelumnya".
- Jika dua gambar tampak mirip (mis. dua kasus Statistika), bedakan keterangannya dari isi masing-masing gambar, bukan dari gambar yang lain.
- Jika ada lebih dari satu kasus Post-Test, Analisis Hasil Post-Test membahas tiap kasus secara terpisah sesuai urutan gambar.

Tugas Anda (kembalikan HANYA JSON valid tanpa markdown/penjelasan lain):
1. "toolsMaterials": array string berisi daftar Alat dan Bahan praktikum (mis. ["Laptop / PC", "Dev C++"] atau sesuai modul & materi).
2. "workSteps": array string berisi 4-8 Langkah Kerja praktikum yang runtut (kalimat perintah sederhana seperti yang ditulis mahasiswa, mis. "Membuat program C++ dengan ...").
3. "resultImageDescriptions": array string sepanjang {len(result_images)} elemen berisi keterangan teknis singkat (1-2 kalimat) untuk setiap Gambar Hasil Praktikum sesuai urutan gambar yang dikirim.
4. "codeBlockDescriptions": array string sepanjang {len(code_blocks)} elemen berisi penjelasan singkat (1-2 kalimat) untuk setiap Kode Program Hasil Praktikum (Kode Program 2.x) sesuai urutan.
5. "posttestImageDescriptions": array string sepanjang {len(posttest_images)} elemen berisi keterangan teknis singkat untuk setiap Gambar Post-Test sesuai urutan gambar yang dikirim.
6. "posttestCodeBlockDescriptions": array string sepanjang {len(posttest_code_blocks)} elemen berisi penjelasan singkat untuk setiap Kode Program Post-Test (Kode Program 3.x) sesuai urutan.
7. "analysisText": string berisi Analisis Hasil praktikum yang menjelaskan alur kerja program/percobaan, output yang dihasilkan, dan keterkaitannya dengan konsep materi (2-3 paragraf, sudut pandang "saya", bahasa mahasiswa).
8. "posttestAnalysis": string berisi Analisis Hasil Post-Test jika ada gambar atau kode Post-Test (atau "" jika tidak ada).
9. "reviewText": string berisi Ulasan / Refleksi Praktikum memenuhi Rubrik Skor 5 (wajib spesifik memuat: pembelajaran yang didapat, kendala yang dihadapi, solusi yang dilakukan, hasil, serta temuan — ditulis sebagai cerita "saya" yang jujur dan konkret, bukan kalimat template).

Format JSON persis:
{{
  "toolsMaterials": ["..."],
  "workSteps": ["..."],
  "resultImageDescriptions": ["..."],
  "codeBlockDescriptions": ["..."],
  "posttestImageDescriptions": ["..."],
  "posttestCodeBlockDescriptions": ["..."],
  "analysisText": "...",
  "posttestAnalysis": "...",
  "reviewText": "..."
}}"""

        parts: List[Dict[str, Any]] = [{"text": prompt_text}]
        for idx, img in enumerate(result_images[:6], start=1):
            inline = _extract_inline_image(img.get("dataUrl") or "")
            if inline:
                parts.append({"text": f"[Gambar Hasil Praktikum 2.{idx}: {(img.get('title') or '').strip()}]"})
                parts.append(inline)

        for idx, img in enumerate(posttest_images[:4], start=1):
            inline = _extract_inline_image(img.get("dataUrl") or "")
            if inline:
                parts.append({"text": f"[Gambar Post-Test 3.{idx}: {(img.get('title') or '').strip()}]"})
                parts.append(inline)

    env_model = (os.environ.get("GEMINI_MODEL") or "").strip()
    candidate_models = [env_model] if env_model else ["gemini-3.8-flash"]

    body = json.dumps(
        {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.4,
                "responseMimeType": "application/json",
            },
        }
    ).encode("utf-8")

    resp_data = None
    used_model = ""
    last_err = None
    tried = set()
    idx = 0
    discovered = False

    # Selama menunggu respons Gemini (satu panggilan bisa sampai 120 detik),
    # gerakkan progres perlahan 46% -> 80% supaya bar tidak diam di 45%.
    _hb_stop = threading.Event()

    def _heartbeat():
        for _ in range(96):
            if _hb_stop.wait(2.5):
                break
            if _progress_state["pct"] < 80:
                _emit(_progress_state["pct"] + 1, "Menganalisis dengan AI…")

    threading.Thread(target=_heartbeat, daemon=True).start()

    while idx < len(candidate_models):
        model = candidate_models[idx]
        idx += 1
        if not model or model in tried:
            continue
        tried.add(model)

        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        _emit(45, f"Menganalisis dengan AI ({model})…")
        for attempt in range(2):
            req = urllib.request.Request(
                endpoint,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))
                    used_model = model
                    break
            except (TimeoutError, socket.timeout):
                last_err = RuntimeError(
                    "Permintaan ke Gemini API melewati batas waktu (timeout). Silakan coba lagi atau kurangi jumlah/ukuran gambar."
                )
                if attempt == 0:
                    time.sleep(1)
                    continue
                break
            except urllib.error.HTTPError as err:
                detail = err.read().decode("utf-8", errors="ignore")
                if err.code in (503, 429):
                    last_err = RuntimeError(
                        "Server Gemini sedang sibuk / kelebihan beban (503). Silakan tunggu beberapa detik lalu klik Generate lagi."
                    )
                    if attempt == 0:
                        time.sleep(2)
                        continue
                    break
                if err.code == 400 and ("modality" in detail.lower() or "image" in detail.lower()):
                    if last_err is None:
                        last_err = RuntimeError(f"Gemini API error (400): {detail[:300]}")
                    break
                if err.code == 404:
                    if last_err is None:
                        last_err = RuntimeError(f"Gemini API error (404): {detail[:300]}")
                    break
                raise RuntimeError(f"Gemini API error ({err.code}): {detail[:300]}") from err
            except urllib.error.URLError as err:
                raise RuntimeError(f"Gagal menghubungi Gemini API: {err.reason}") from err

        if resp_data is not None:
            break

        # Jika model utama gagal (503/404), temukan model lain yang aktif di API key user
        if not discovered and not env_model:
            discovered = True
            for alt in _discover_available_models(api_key):
                if alt not in tried:
                    candidate_models.append(alt)

    if resp_data is None and len(parts) > 1:
        # Fallback terakhir: coba kirim text-only (tanpa inline gambar) jika model aktif tidak mendukung gambar
        text_only_body = json.dumps(
            {
                "contents": [{"parts": [parts[0]]}],
                "generationConfig": {
                    "temperature": 0.4,
                    "responseMimeType": "application/json",
                },
            }
        ).encode("utf-8")
        for model in candidate_models:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(
                endpoint,
                data=text_only_body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))
                    break
            except Exception:
                continue

    if resp_data is None:
        _hb_stop.set()
        raise last_err or RuntimeError("Gagal menghubungi Gemini API.")

    candidates = resp_data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini API tidak mengembalikan kandidat respons.")

    text_parts = [
        p.get("text", "")
        for p in (candidates[0].get("content") or {}).get("parts", [])
        if p.get("text")
    ]
    _hb_stop.set()
    _emit(85, "Menyusun hasil analisis & struktur…")
    raw_json = _strip_json_fences("\n".join(text_parts))
    parsed = json.loads(raw_json)

    # Per-image pass: kalau ada >=2 gambar Post-Test, keterangan tiap gambar
    # dibuat ulang lewat panggilan terpisah yang hanya melihat SATU gambar,
    # supaya keterangan kasus 2 tidak lagi tercampur isi kasus 1.
    # Gagal di satu gambar -> pakai keterangan dari panggilan utama.
    # (Dilewati kalau panggilan utama gagal total dan jatuh ke text-only:
    # model itu belum terbukti bisa membaca gambar.)
    if len(posttest_images) >= 2 and used_model:
        _emit(90, "Memeriksa ulang keterangan tiap gambar Post-Test…")
        main_descs = [str(x).strip() for x in (parsed.get("posttestImageDescriptions") or [])]
        refined = list(main_descs)
        for idx, img in enumerate(posttest_images):
            try:
                one = _describe_single_posttest_image(
                    api_key,
                    used_model,
                    module_name,
                    topic_title,
                    meeting_number,
                    img,
                    f"Gambar Post-Test 3.{idx + 1}",
                )
            except Exception:
                one = ""
            if one:
                if idx < len(refined):
                    refined[idx] = one
                else:
                    refined.extend([""] * (idx - len(refined)))
                    refined.append(one)
        parsed["posttestImageDescriptions"] = refined

    _emit(100, "Selesai")

    return {
        "toolsMaterials": [str(x).strip() for x in (parsed.get("toolsMaterials") or []) if str(x).strip()],
        "workSteps": [str(x).strip() for x in (parsed.get("workSteps") or []) if str(x).strip()],
        "resultImageDescriptions": [str(x).strip() for x in (parsed.get("resultImageDescriptions") or [])],
        "codeBlockDescriptions": [str(x).strip() for x in (parsed.get("codeBlockDescriptions") or [])],
        "posttestImageDescriptions": [str(x).strip() for x in (parsed.get("posttestImageDescriptions") or [])],
        "posttestCodeBlockDescriptions": [str(x).strip() for x in (parsed.get("posttestCodeBlockDescriptions") or [])],
        "analysisText": str(parsed.get("analysisText") or "").strip(),
        "posttestAnalysis": str(parsed.get("posttestAnalysis") or "").strip(),
        "reviewText": str(parsed.get("reviewText") or "").strip(),
    }
