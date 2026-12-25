const STORAGE_KEY = "laprakin_draft_v1";
const TUTORIAL_SEEN_KEY = "laprakin_tutorial_seen_v1";

const _DEFAULT_MODULES_CONFIG = {
  kdjk: {
    name: "Komunikasi Data & Jaringan Komputer",
    short: "KDJK",
    meetings: 14,
    needsPj: false,
    tools: "Cisco Packet Tracer & Winbox",
    topics: [
      "Sistem Perkabelan (Straight & Cross)",
      "Pengalamatan IP (Subnetting & Supernetting)",
      "Konfigurasi Point to Point Menggunakan Ubiquiti",
      "Fiber Optik",
      "LAN dan Aplikasi (Cisco Packet Tracer)",
      "Subnetting dan Superneting (CIDR)",
      "Routing (Static, RIP, EIGRP, OSPF)",
      "DHCP Server dan Domain Name Server (DNS)",
      "Virtual LAN (VLAN)",
      "Web Server dan Proxy Server",
      "Wireless LAN",
      "User Profile (Hotspot MikroTik)",
      "Manajemen Bandwidth",
      "Virtual Private Network (VPN)",
    ],
  },
  sdata: {
    name: "Struktur Data",
    short: "SData",
    meetings: 11,
    needsPj: true,
    tools: "C++",
    topics: [
      "Array Statis",
      "Array Dinamis",
      "Linked List",
      "Variasi Linked List (Circular & Doubly Linked List)",
      "Stack dengan Array",
      "Queue",
      "Circular Queue",
      "Priority Queue",
      "Tree (General Tree)",
      "Binary Search Tree (BST)",
      "BST Seimbang (AVL Tree)",
    ],
  },
  basdat: {
    name: "Basis Data",
    short: "BasisData",
    meetings: 12,
    needsPj: false,
    tools: "MySQL, ERD & MongoDB",
    topics: [
      "Identifikasi Entitas untuk Studi Proyek",
      "Konversi Model Data ke Tabel",
      "Normalisasi (1NF, 2NF, 3NF)",
      "Data Definition Language (DDL)",
      "Indeks",
      "DML dan Fungsi Agregasi",
      "Relasi Tabel dengan Join",
      "Trigger, Keamanan Data, dan Stored Procedure",
      "Pengenalan NoSQL (MongoDB Atlas & Compass)",
      "Operasi CRUD pada NoSQL",
      "NoSQL Index dan Agregasi",
      "NoSQL - Pemrograman dengan Python (PyMongo)",
    ],
  },
  statistika: {
    name: "Statistika Informatika",
    short: "Statistika",
    meetings: 14,
    needsPj: true,
    tools: "SPSS, MS Excel & Python",
    topics: [
      "Pembentukan Distribusi Frekuensi",
      "Pembentukan Distribusi Frekuensi Kumulatif",
      "Ukuran Pemusatan: Mean dan Median",
      "Ukuran Pemusatan: Modus dan Kuartil",
      "Ukuran Penyebaran Data: Deviasi Rata & Standar Deviasi",
      "Ukuran Penyebaran Data dengan Pemrograman Python",
      "Probabilistik Dasar dan Probabilistik Bersyarat",
      "Distribusi Teoritis (Binomial dan Normal)",
      "Distribusi Teoritis (Hipergeometrik dan Poisson)",
      "Uji Hipotesis (Parameter Mean - 1 Sampel)",
      "Uji Hipotesis dengan 2 Sampel Berpasangan",
      "Uji Reliabilitas dan Uji Validitas",
      "Inhal Praktikum",
      "Ujian Responsi Praktikum",
    ],
  },
};

const MODULES_CONFIG = (() => {
  const raw = window.MODULES_DATA;
  if (!raw || typeof raw !== "object" || !Object.keys(raw).length) {
    return _DEFAULT_MODULES_CONFIG;
  }
  const built = {};
  Object.entries(raw).forEach(([key, meta]) => {
    built[key] = {
      name: meta.name || key,
      short: meta.short || meta.name || key,
      meetings: Number(meta.meetings) || (Array.isArray(meta.topics) ? meta.topics.length : 14),
      needsPj: Boolean(meta.needs_pj ?? meta.needsPj),
      tools: meta.tools || "VS Code",
      filenameFormat: meta.filename_format || meta.filenameFormat || "",
      topics: Array.isArray(meta.topics) ? meta.topics : [],
    };
  });
  return built;
})();

const TECH_TERMS_REGEX = /\b(Cisco Packet Tracer|TCP\/IP|IP address|primary key|foreign key|linked list|standar deviasi|ping|router|switch|server|client|gateway|subnet|protocol|packet|database|query|table|array|stack|queue|pointer|struct|tree|graph|output|input|software|hardware|browser|localhost|syntax|error|debug|compile|execute|mean|median|modus|varians|regresi|korelasi|anova|hipotesis|dataset|flowchart|topology|interface|ethernet|wireless|DNS|DHCP|HTTP|HTTPS|SQL|ERD|MySQL|Minitab|SPSS)\b/gi;

let currentStep = 1;
let state = createDefaultState();

const _DEFAULT_MODULE_SLOTS = {
  sdata: {
    Senin: ["10.00-11.30", "12.15-13.45", "15.15-16.45"],
    Selasa: ["10.00-11.30", "12.15-13.45"],
    Rabu: ["10.00-11.30"],
    Kamis: ["10.00-11.30"],
  },
  basdat: {
    Senin: ["07.00-10.00", "12.15-15.15"],
    Rabu: ["07.00-10.00", "15.15-18.15"],
    Kamis: ["07.00-10.00"],
    Jumat: ["08.30-11.30"],
  },
  kdjk: {
    Senin: ["08.30-11.30"],
    Selasa: ["07.00-10.00", "15.15-18.15"],
    Rabu: ["07.00-10.00"],
    Kamis: ["07.00-10.00"],
    Jumat: ["07.00-10.00"],
  },
  statistika: {
    Rabu: ["12.15-15.15"],
    Kamis: ["12.15-15.15", "15.15-18.15"],
    Jumat: ["07.00-10.00", "15.15-18.15"],
  },
};

const MODULE_SLOTS = (() => {
  const merged = { ..._DEFAULT_MODULE_SLOTS };
  const raw = window.MODULES_DATA;
  if (raw && typeof raw === "object") {
    Object.entries(raw).forEach(([key, meta]) => {
      if (meta && meta.slots && typeof meta.slots === "object" && Object.keys(meta.slots).length) {
        merged[key] = meta.slots;
      }
    });
  }
  return merged;
})();

function updateDayOptions() {
  const dayEl = document.getElementById("dayName");
  if (!dayEl) return;
  const modSlots = MODULE_SLOTS[state.moduleKey];
  const validDays =
    modSlots && Object.keys(modSlots).length
      ? Object.keys(modSlots)
      : ["Senin", "Selasa", "Rabu", "Kamis", "Jumat"];

  dayEl.innerHTML =
    '<option value="">-- Pilih Hari --</option>' +
    validDays.map((d) => `<option value="${d}">${d}</option>`).join("");

  if (validDays.includes(state.dayName)) {
    dayEl.value = state.dayName;
  } else {
    state.dayName = "";
    dayEl.value = "";
  }
}

function updateSlotOptions() {
  const selectEl = document.getElementById("execTime");
  if (!selectEl) return;
  const mod = state.moduleKey;
  const day = (state.dayName || "").trim();

  if (!mod || !day) {
    selectEl.disabled = true;
    selectEl.innerHTML = '<option value="">Pilih modul dan hari dulu</option>';
    state.execTime = "";
    return;
  }

  const defaultSlots = ["07.00-10.00", "08.30-11.30", "10.00-11.30", "12.15-13.45", "12.15-15.15", "15.15-16.45", "15.15-18.15"];
  const slots = MODULE_SLOTS[mod] ? (MODULE_SLOTS[mod][day] || []) : defaultSlots;
  if (!slots.length) {
    selectEl.disabled = true;
    selectEl.innerHTML = '<option value="">Tidak ada jadwal slot di hari ini</option>';
    state.execTime = "";
    return;
  }

  selectEl.disabled = false;
  selectEl.innerHTML =
    '<option value="">-- Pilih Jam / Slot --</option>' +
    slots.map((s) => `<option value="${s}">${s}</option>`).join("");

  if (slots.includes(state.execTime)) {
    selectEl.value = state.execTime;
  } else {
    state.execTime = "";
    selectEl.value = "";
  }
}

function createDefaultState() {
  return {
    moduleKey: "kdjk",
    nim: document.getElementById("nim")?.value || "",
    studentName: document.getElementById("studentName")?.value || "",
    meetingNumber: 1,
    className: "",
    topicTitle: "",
    dayName: "",
    execDate: new Date().toISOString().slice(0, 10),
    execTime: "",
    pjAssistant: "",
    hasPretest: true,
    pretestImages: [],
    pretestQAs: [],
    resultImages: [],
    codeBlocks: [],
    toolsMaterials: [],
    workSteps: [],
    analysisText: "",
    reviewText: "",
    hasPosttest: true,
    posttestImages: [],
    posttestCodeBlocks: [],
    posttestQAs: [],
    posttestAnalysis: "",
    referencesText: "",
  };
}

function showToast(message, type = "info") {
  const container = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function saveDraft() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    const status = document.getElementById("autosaveStatus");
    if (status) {
      status.textContent = "Tersimpan otomatis (" + new Date().toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" }) + ")";
    }
  } catch (e) {
    // Ignore quota errors on large images
  }
}

function loadDraft() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    state = { ...createDefaultState(), ...parsed };
    if (!MODULES_CONFIG[state.moduleKey]) {
      state.moduleKey = Object.keys(MODULES_CONFIG)[0] || "kdjk";
    }
    if (!state.nim) {
      state.nim = document.getElementById("nim")?.value || "";
    }
    if (!state.studentName) {
      state.studentName = document.getElementById("studentName")?.value || "";
    }
  } catch (e) {
    state = createDefaultState();
  }
}

function resetDraft() {
  localStorage.removeItem(STORAGE_KEY);
  state = createDefaultState();
  syncInputsFromState();
  renderAll();
  goToStep(1);
  showToast("Draft berhasil direset.", "info");
}

function sanitizePart(val) {
  return String(val || "")
    .trim()
    .replace(/[\\/:*?"<>|]+/g, "")
    .replace(/\s+/g, " ") || "TanpaNama";
}

function getOfficialFilename() {
  const nim = sanitizePart(state.nim || "2500018000");
  const nim3 = nim.length >= 3 ? nim.slice(-3) : nim;
  const name = sanitizePart(state.studentName || "Nama");
  const meet = String(state.meetingNumber || 1).trim() || "1";
  const slotRaw = `${(state.dayName || "").trim()} ${(state.execTime || "").trim()}`.trim();
  const slot = slotRaw ? sanitizePart(slotRaw) : "Slot";
  const pj = (state.pjAssistant || "").trim() ? sanitizePart(state.pjAssistant) : "PJ";

  const mod = MODULES_CONFIG[state.moduleKey];
  const shortPart = sanitizePart((mod && mod.short) || state.moduleKey.toUpperCase());
  const fmt = mod && mod.filenameFormat ? mod.filenameFormat.trim() : "";

  if (fmt) {
    let rendered = fmt
      .replace(/\{nim\}/g, nim)
      .replace(/\{nim3\}/g, nim3)
      .replace(/\{nama\}/g, name)
      .replace(/\{pertemuan\}/g, meet)
      .replace(/\{N\}/g, meet)
      .replace(/\{slot\}/g, slot)
      .replace(/\{pj\}/g, pj)
      .replace(/\{short\}/g, shortPart);
    rendered = sanitizePart(rendered);
    if (!rendered.toLowerCase().endsWith(".docx")) rendered += ".docx";
    return rendered;
  }

  if (state.moduleKey === "sdata") return `Pert${meet}_${nim3}_${name}_SData_${slot}_${pj}.docx`;
  if (state.moduleKey === "kdjk") return `${nim}_${name}_${meet}_KDJK.docx`;
  if (state.moduleKey === "basdat") return `Pertemuan ${meet}_${nim}_${name}.docx`;
  if (state.moduleKey === "statistika") return `${nim}_${name}_${slot}_${pj}_STATISTIKA(${meet}).docx`;
  return `${nim}_${name}_${meet}_${shortPart}.docx`;
}

function syncInputsFromState() {
  document.querySelectorAll('input[name="moduleKey"]').forEach((r) => {
    r.checked = r.value === state.moduleKey;
    r.closest(".module-card").classList.toggle("selected", r.checked);
  });
  document.getElementById("nim").value = state.nim;
  document.getElementById("studentName").value = state.studentName;
  document.getElementById("meetingNumber").value = state.meetingNumber;
  document.getElementById("className").value = state.className || "";
  document.getElementById("topicTitle").value = state.topicTitle;
  updateDayOptions();
  document.getElementById("execDate").value = state.execDate;
  updateSlotOptions();
  document.getElementById("pjAssistant").value = state.pjAssistant;
  document.getElementById("pjGroup").style.display = MODULES_CONFIG[state.moduleKey].needsPj ? "block" : "none";

  document.getElementById("hasPretest").checked = state.hasPretest;
  document.getElementById("pretestSection").style.display = state.hasPretest ? "block" : "none";

  document.getElementById("reviewText").value = state.reviewText;
  const toolsEl = document.getElementById("toolsMaterialsText");
  if (toolsEl) toolsEl.value = (state.toolsMaterials || []).join("\n");
  const stepsEl = document.getElementById("workStepsText");
  if (stepsEl) stepsEl.value = (state.workSteps || []).join("\n");
  const analysisEl = document.getElementById("analysisText");
  if (analysisEl) analysisEl.value = state.analysisText || "";
  const postAnalysisEl = document.getElementById("posttestAnalysisText");
  if (postAnalysisEl) postAnalysisEl.value = state.posttestAnalysis || "";

  document.getElementById("hasPosttest").checked = state.hasPosttest;
  document.getElementById("posttestSection").style.display = state.hasPosttest ? "block" : "none";
}

function bindInputs() {
  document.querySelectorAll('input[name="moduleKey"]').forEach((radio) => {
    radio.addEventListener("change", (e) => {
      const nextMod = e.target.value;
      if (nextMod !== state.moduleKey) {
        state.moduleKey = nextMod;
        const maxM = MODULES_CONFIG[nextMod].meetings || 14;
        if (state.meetingNumber > maxM) state.meetingNumber = 1;
        // Auto-fill topic preset for the selected module & meeting
        const topics = MODULES_CONFIG[nextMod].topics || [];
        state.topicTitle = topics[(state.meetingNumber || 1) - 1] || "";
        state.execDate = "";
        state.execTime = "";
        if (!MODULES_CONFIG[nextMod].needsPj) state.pjAssistant = "";
        syncInputsFromState();
        renderAll();
        saveDraft();
        showToast(`Modul diubah ke ${MODULES_CONFIG[nextMod].short}. Judul materi disesuaikan otomatis.`, "info");
      }
    });
  });

  const textFields = [
    ["nim", "nim"],
    ["studentName", "studentName"],
    ["meetingNumber", "meetingNumber"],
    ["className", "className"],
    ["topicTitle", "topicTitle"],
    ["dayName", "dayName"],
    ["execDate", "execDate"],
    ["execTime", "execTime"],
    ["pjAssistant", "pjAssistant"],
    ["analysisText", "analysisText"],
    ["reviewText", "reviewText"],
    ["posttestAnalysisText", "posttestAnalysis"],
  ];

  const toolsEl = document.getElementById("toolsMaterialsText");
  if (toolsEl) {
    toolsEl.addEventListener("input", () => {
      state.toolsMaterials = toolsEl.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      saveDraft();
      renderLivePreview();
    });
  }
  const stepsEl = document.getElementById("workStepsText");
  if (stepsEl) {
    stepsEl.addEventListener("input", () => {
      state.workSteps = stepsEl.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      saveDraft();
      renderLivePreview();
    });
  }

  textFields.forEach(([elId, key]) => {
    const el = document.getElementById(elId);
    if (!el) return;
    const evt = el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(evt, () => {
      if (elId === "meetingNumber") {
        const mod = MODULES_CONFIG[state.moduleKey];
        const maxM = mod.meetings || 14;
        const prevMeeting = state.meetingNumber || 1;
        const nextMeeting = Math.min(maxM, Math.max(1, parseInt(el.value || "1", 10)));
        const prevPreset = (mod.topics || [])[prevMeeting - 1] || "";
        state.meetingNumber = nextMeeting;
        if (!state.topicTitle.trim() || state.topicTitle === prevPreset) {
          state.topicTitle = (mod.topics || [])[nextMeeting - 1] || state.topicTitle;
          const topicEl = document.getElementById("topicTitle");
          if (topicEl) topicEl.value = state.topicTitle;
        }
      } else {
        state[key] = el.value;
      }
      if (key === "dayName") {
        updateSlotOptions();
      }
      saveDraft();
      renderLivePreview();
      if (key === "reviewText") updateWordMeter();
      if (currentStep === 5) renderReviewChecklist();
    });
  });

  document.getElementById("hasPretest").addEventListener("change", (e) => {
    state.hasPretest = e.target.checked;
    document.getElementById("pretestSection").style.display = state.hasPretest ? "block" : "none";
    saveDraft();
    renderLivePreview();
  });

  document.getElementById("hasPosttest").addEventListener("change", (e) => {
    state.hasPosttest = e.target.checked;
    document.getElementById("posttestSection").style.display = state.hasPosttest ? "block" : "none";
    saveDraft();
    renderLivePreview();
  });

  setupUploadZone("pretestDropzone", "pretestFileInput", "pretestImages");
  setupUploadZone("resultDropzone", "resultFileInput", "resultImages");
  setupUploadZone("posttestDropzone", "posttestFileInput", "posttestImages");

  // Ctrl+V paste support based on active step
  document.addEventListener("paste", (e) => {
    const items = e.clipboardData?.items || [];
    for (const item of items) {
      if (item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (!file) continue;
        if (currentStep === 2 && state.hasPretest) readImageFile(file, "pretestImages");
        else if (currentStep === 3) readImageFile(file, "resultImages");
        else if (currentStep === 4 && state.hasPosttest) readImageFile(file, "posttestImages");
      }
    }
  });
}

function setupUploadZone(dropzoneId, inputId, targetArrayKey) {
  const dz = document.getElementById(dropzoneId);
  const inp = document.getElementById(inputId);
  if (!dz || !inp) return;

  dz.addEventListener("click", () => inp.click());
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    Array.from(e.dataTransfer.files).forEach((f) => readImageFile(f, targetArrayKey));
  });
  inp.addEventListener("change", (e) => {
    Array.from(e.target.files).forEach((f) => readImageFile(f, targetArrayKey));
    inp.value = "";
  });
}

function readImageFile(file, targetArrayKey) {
  if (!file.type.startsWith("image/")) return;
  const reader = new FileReader();
  reader.onload = () => {
    state[targetArrayKey].push({
      dataUrl: reader.result,
      title: "",
      description: "",
    });
    saveDraft();
    renderImageLists();
    renderLivePreview();
    showToast("Foto berhasil ditambahkan.", "success");
  };
  reader.readAsDataURL(file);
}

function renderImageLists() {
  renderImageCollection("pretestImagesList", "pretestImages", "Gambar 1", false);
  renderImageCollection("resultImagesList", "resultImages", "Gambar 2", true);
  renderImageCollection("posttestImagesList", "posttestImages", "Gambar 3", false, "Contoh: Kasus 1 — Uji Normalitas");
  renderPretestQAs();
  renderCodeBlocks();
  renderPosttestCodeBlocks();
  renderPosttestQAs();
}

function renderImageCollection(containerId, key, prefix, descRequired, titlePlaceholder) {
  const el = document.getElementById(containerId);
  if (!el) return;
  el.innerHTML = "";
  state[key].forEach((img, idx) => {
    const item = document.createElement("div");
    item.className = "block-item";
    item.innerHTML = `
      <div class="block-item-header">
        <span class="block-badge">${prefix}.${idx + 1}</span>
        <button type="button" class="btn btn-outline btn-sm" onclick="removeImage('${key}', ${idx})">Hapus</button>
      </div>
      <img src="${img.dataUrl}" class="thumb-preview" alt="${prefix}.${idx + 1}" />
      <div class="form-group">
        <label class="form-label">Judul Foto</label>
        <input class="form-control" type="text" value="${escapeHtml(img.title)}" placeholder="${escapeHtml(titlePlaceholder || "Contoh: Hasil Ping ke Gateway")}" oninput="updateImageField('${key}', ${idx}, 'title', this.value)" />
      </div>
      <div class="form-group" style="margin-bottom: 0;">
        <label class="form-label">Keterangan Foto / Langkah Kerja ${descRequired ? '<span class="req">*</span>' : ''}</label>
        <textarea class="form-control" rows="2" placeholder="Jelaskan langkah kerja atau hasil pada gambar ini..." oninput="updateImageField('${key}', ${idx}, 'description', this.value)">${escapeHtml(img.description)}</textarea>
      </div>
    `;
    el.appendChild(item);
  });
}

function updateImageField(key, idx, field, value) {
  state[key][idx][field] = value;
  saveDraft();
  renderLivePreview();
}

function removeImage(key, idx) {
  state[key].splice(idx, 1);
  saveDraft();
  renderImageLists();
  renderLivePreview();
}

function addPretestQA() {
  state.pretestQAs.push({ question: "", answer: "" });
  saveDraft();
  renderPretestQAs();
  renderLivePreview();
}

function renderPretestQAs() {
  const el = document.getElementById("pretestQAList");
  if (!el) return;
  el.innerHTML = "";
  state.pretestQAs.forEach((qa, idx) => {
    const box = document.createElement("div");
    box.className = "block-item";
    box.innerHTML = `
      <div class="block-item-header">
        <span class="block-badge">Pertanyaan #${idx + 1}</span>
        <button type="button" class="btn btn-outline btn-sm" onclick="removePretestQA(${idx})">Hapus</button>
      </div>
      <div class="form-group">
        <label class="form-label">Soal (Opsional)</label>
        <input class="form-control" type="text" value="${escapeHtml(qa.question)}" placeholder="Tuliskan soal Pre-Test..." oninput="updateQA(${idx}, 'question', this.value)" />
      </div>
      <div class="form-group" style="margin-bottom: 0;">
        <label class="form-label">Jawaban (Opsional)</label>
        <textarea class="form-control" rows="2" placeholder="Tuliskan jawaban..." oninput="updateQA(${idx}, 'answer', this.value)">${escapeHtml(qa.answer)}</textarea>
      </div>
    `;
    el.appendChild(box);
  });
}

function updateQA(idx, field, val) {
  state.pretestQAs[idx][field] = val;
  saveDraft();
  renderLivePreview();
}

function removePretestQA(idx) {
  state.pretestQAs.splice(idx, 1);
  saveDraft();
  renderPretestQAs();
  renderLivePreview();
}

function addCodeBlock() {
  if (!Array.isArray(state.codeBlocks)) state.codeBlocks = [];
  state.codeBlocks.push({ title: "", code: "", description: "" });
  saveDraft();
  renderCodeBlocks();
  renderLivePreview();
}

function _buildLineNumbers(code) {
  const count = Math.max(1, String(code || "").split(/\r?\n/).length);
  return Array.from({ length: count }, (_, i) => `<span>${i + 1}</span>`).join("");
}

const _ODP_KEYWORDS = new Set([
  "if", "else", "elif", "for", "while", "do", "switch", "case", "default",
  "break", "continue", "return", "try", "catch", "except", "finally", "throw",
  "raise", "import", "from", "as", "using", "namespace", "class", "struct",
  "enum", "interface", "extends", "implements", "public", "private", "protected",
  "static", "final", "const", "let", "var", "def", "function", "async", "await",
  "new", "delete", "sizeof", "typedef", "template", "typename", "virtual",
  "override", "in", "is", "not", "and", "or", "pass", "with", "yield", "lambda",
  "true", "false", "null", "nullptr", "None", "True", "False", "undefined"
]);

const _ODP_TYPES = new Set([
  "int", "long", "short", "char", "float", "double", "bool", "void", "auto",
  "string", "str", "list", "dict", "set", "tuple", "vector", "map", "pair",
  "std", "cout", "cin", "endl", "printf", "scanf", "print", "input", "len",
  "range", "self", "this", "super", "console", "document", "window", "Math",
  "String", "Number", "Boolean", "Array", "Object", "Promise", "size_t"
]);

const _ODP_TOKEN_RE = /\/\*[\s\S]*?\*\/|\/\/.*$|^#\s*(?:include|define|ifdef|ifndef|endif|if|else|elif|pragma)\b.*$|^#.*$|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\$[A-Za-z_]\w*|\b(?:0[xX][0-9a-fA-F]+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\b|\b[A-Za-z_]\w*(?=\s*\()|(?<=\.|->)[A-Za-z_]\w*\b|\b[A-Z][A-Z0-9_]{2,}\b|\b[A-Za-z_]\w*\b|(?:<<|>>|->|::|===|!==|==|!=|<=|>=|&&|\|\||[+\-*/%=<>!&|^~]+)/gm;

function _highlightOneDarkPro(code) {
  const src = String(code || "");
  if (!src) return "\n";
  let out = "";
  let last = 0;
  _ODP_TOKEN_RE.lastIndex = 0;
  let m;
  while ((m = _ODP_TOKEN_RE.exec(src)) !== null) {
    if (m.index > last) {
      out += escapeHtml(src.slice(last, m.index));
    }
    const tok = m[0];
    let cls = "";
    if (tok.startsWith("/*") || tok.startsWith("//")) {
      cls = "tok-comment";
    } else if (tok.startsWith("#")) {
      if (/^#\s*include\b/.test(tok)) {
        const incMatch = tok.match(/^(#\s*include\s*)(<[^>]+>|"[^"]+")(.*)$/);
        if (incMatch) {
          out += `<span class="tok-macro">${escapeHtml(incMatch[1])}</span><span class="tok-string">${escapeHtml(incMatch[2])}</span>${escapeHtml(incMatch[3])}`;
          last = _ODP_TOKEN_RE.lastIndex;
          continue;
        }
      }
      cls = /^#\s*(?:include|define|ifdef|ifndef|endif|if|else|elif|pragma)\b/.test(tok)
        ? "tok-macro"
        : "tok-comment";
    } else if (tok.startsWith('"') || tok.startsWith("'") || tok.startsWith("`")) {
      cls = "tok-string";
    } else if (tok.startsWith("$")) {
      cls = "tok-var";
    } else if (/^\d/.test(tok)) {
      cls = "tok-number";
    } else if (/^[A-Za-z_]/.test(tok)) {
      const prevChar = m.index > 0 ? src[m.index - 1] : "";
      const prevTwo = m.index > 1 ? src.slice(m.index - 2, m.index) : "";
      if (_ODP_KEYWORDS.has(tok)) cls = "tok-keyword";
      else if (_ODP_TYPES.has(tok)) cls = "tok-type";
      else if (src.slice(_ODP_TOKEN_RE.lastIndex).match(/^\s*\(/)) cls = "tok-func";
      else if (prevChar === "." || prevTwo === "->") cls = "tok-var";
      else if (/^[A-Z][A-Z0-9_]{2,}$/.test(tok)) cls = "tok-number";
      else cls = "tok-ident";
    } else {
      cls = "tok-op";
    }
    const safe = escapeHtml(tok);
    out += cls ? `<span class="${cls}">${safe}</span>` : safe;
    last = _ODP_TOKEN_RE.lastIndex;
  }
  if (last < src.length) {
    out += escapeHtml(src.slice(last));
  }
  if (src.endsWith("\n")) out += " ";
  return out;
}

function _renderCodeCardHtml({ badge, title, code, description, titlePlaceholder, codePlaceholder, descPlaceholder, onUpdate, onRemove }) {
  const lines = Math.max(1, String(code || "").split(/\r?\n/).length);
  const chars = String(code || "").length;
  return `
    <div class="vscode-titlebar">
      <div class="vscode-dots" aria-hidden="true"><span></span><span></span><span></span></div>
      <div class="vscode-tab">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>
        <span>${badge}</span>
      </div>
      <span class="vscode-theme-pill">One Dark Pro</span>
      <button type="button" class="vscode-del-btn" onclick="${onRemove}">Hapus</button>
    </div>
    <div class="vscode-body">
      <div class="form-group">
        <label class="form-label">Judul Kode Program (Capital Each Words)</label>
        <input class="form-control" type="text" value="${escapeHtml(title)}" placeholder="${titlePlaceholder}" oninput="${onUpdate}('title', this.value)" />
      </div>
      <div class="form-group">
        <label class="form-label">Source Code (Otomatis bernomor baris &amp; Courier New 10pt)</label>
        <div class="vscode-editor-wrap">
          <div class="vscode-gutter" aria-hidden="true">${_buildLineNumbers(code)}</div>
          <div class="vscode-code-stage">
            <pre class="vscode-highlight" aria-hidden="true"><code>${_highlightOneDarkPro(code)}</code></pre>
            <textarea class="vscode-textarea" spellcheck="false" wrap="off" placeholder="${codePlaceholder}"
              onscroll="_syncCodeScroll(this)"
              oninput="${onUpdate}('code', this.value); _syncCodeGutter(this);">${escapeHtml(code)}</textarea>
          </div>
        </div>
        <div class="vscode-statusbar">
          <span>UTF-8 • One Dark Pro • Courier New 10pt</span>
          <span class="vscode-stats">${lines} baris • ${chars} karakter</span>
        </div>
      </div>
      <div class="form-group" style="margin-bottom: 0;">
        <label class="form-label">Penjelasan Kode (Opsional)</label>
        <textarea class="form-control" rows="2" placeholder="${descPlaceholder}" oninput="${onUpdate}('description', this.value)">${escapeHtml(description)}</textarea>
      </div>
    </div>
  `;
}

function _syncCodeScroll(textarea) {
  const wrap = textarea.closest(".vscode-editor-wrap");
  if (!wrap) return;
  const gutter = wrap.querySelector(".vscode-gutter");
  if (gutter) gutter.scrollTop = textarea.scrollTop;
  const hl = wrap.querySelector(".vscode-highlight");
  if (hl) {
    hl.scrollTop = textarea.scrollTop;
    hl.scrollLeft = textarea.scrollLeft;
  }
}

function _syncCodeGutter(textarea) {
  const wrap = textarea.closest(".vscode-editor-wrap");
  if (!wrap) return;
  const gutter = wrap.querySelector(".vscode-gutter");
  if (gutter) {
    gutter.innerHTML = _buildLineNumbers(textarea.value);
    gutter.scrollTop = textarea.scrollTop;
  }
  const hlCode = wrap.querySelector(".vscode-highlight code");
  if (hlCode) {
    hlCode.innerHTML = _highlightOneDarkPro(textarea.value);
  }
  _syncCodeScroll(textarea);
  const stats = wrap.parentElement?.querySelector(".vscode-stats");
  if (stats) {
    const lines = Math.max(1, textarea.value.split(/\r?\n/).length);
    stats.textContent = `${lines} baris • ${textarea.value.length} karakter`;
  }
}

function renderCodeBlocks() {
  const el = document.getElementById("codeBlocksList");
  if (!el) return;
  el.innerHTML = "";
  (state.codeBlocks || []).forEach((cb, idx) => {
    const box = document.createElement("div");
    box.className = "vscode-block-card";
    box.innerHTML = _renderCodeCardHtml({
      badge: `Kode Program 2.${idx + 1}`,
      title: cb.title,
      code: cb.code,
      description: cb.description,
      titlePlaceholder: "Contoh: Implementasi Linked List C++",
      codePlaceholder: "// Tempel source code di sini...",
      descPlaceholder: "Jelaskan alur logika atau fungsi kode...",
      onUpdate: `((f, v) => updateCodeBlock(${idx}, f, v))`,
      onRemove: `removeCodeBlock(${idx})`,
    });
    el.appendChild(box);
  });
}

function updateCodeBlock(idx, field, val) {
  state.codeBlocks[idx][field] = val;
  saveDraft();
  renderLivePreview();
}

function removeCodeBlock(idx) {
  state.codeBlocks.splice(idx, 1);
  saveDraft();
  renderCodeBlocks();
  renderLivePreview();
}

function addPosttestCodeBlock() {
  if (!Array.isArray(state.posttestCodeBlocks)) state.posttestCodeBlocks = [];
  state.posttestCodeBlocks.push({ title: "Post Test", code: "", description: "" });
  saveDraft();
  renderPosttestCodeBlocks();
  renderLivePreview();
}

function renderPosttestCodeBlocks() {
  const el = document.getElementById("posttestCodeBlocksList");
  if (!el) return;
  el.innerHTML = "";
  (state.posttestCodeBlocks || []).forEach((cb, idx) => {
    const box = document.createElement("div");
    box.className = "vscode-block-card";
    box.innerHTML = _renderCodeCardHtml({
      badge: `Kode Program 3.${idx + 1}`,
      title: cb.title,
      code: cb.code,
      description: cb.description,
      titlePlaceholder: "Contoh: Post Test",
      codePlaceholder: "// Tempel source code Post-Test di sini...",
      descPlaceholder: "Jelaskan alur logika kode Post-Test...",
      onUpdate: `((f, v) => updatePosttestCodeBlock(${idx}, f, v))`,
      onRemove: `removePosttestCodeBlock(${idx})`,
    });
    el.appendChild(box);
  });
}

function updatePosttestCodeBlock(idx, field, val) {
  state.posttestCodeBlocks[idx][field] = val;
  saveDraft();
  renderLivePreview();
}

function removePosttestCodeBlock(idx) {
  state.posttestCodeBlocks.splice(idx, 1);
  saveDraft();
  renderPosttestCodeBlocks();
  renderLivePreview();
}

function addPosttestQA() {
  if (!Array.isArray(state.posttestQAs)) state.posttestQAs = [];
  state.posttestQAs.push({ question: "", answer: "" });
  saveDraft();
  renderPosttestQAs();
  renderLivePreview();
}

function renderPosttestQAs() {
  const el = document.getElementById("posttestQAList");
  if (!el) return;
  el.innerHTML = "";
  (state.posttestQAs || []).forEach((qa, idx) => {
    const box = document.createElement("div");
    box.className = "block-item";
    box.innerHTML = `
      <div class="block-item-header">
        <span class="block-badge">Soal Post-Test #${idx + 1}</span>
        <button type="button" class="btn btn-outline btn-sm" onclick="removePosttestQA(${idx})">Hapus</button>
      </div>
      <div class="form-group">
        <label class="form-label">Pertanyaan (Opsional)</label>
        <input class="form-control" type="text" value="${escapeHtml(qa.question)}" placeholder="Tuliskan soal Post-Test..." oninput="updatePosttestQA(${idx}, 'question', this.value)" />
      </div>
      <div class="form-group" style="margin-bottom: 0;">
        <label class="form-label">Jawaban (Opsional)</label>
        <textarea class="form-control" rows="2" placeholder="Tuliskan jawaban..." oninput="updatePosttestQA(${idx}, 'answer', this.value)">${escapeHtml(qa.answer)}</textarea>
      </div>
    `;
    el.appendChild(box);
  });
}

function updatePosttestQA(idx, field, val) {
  state.posttestQAs[idx][field] = val;
  saveDraft();
  renderLivePreview();
}

function removePosttestQA(idx) {
  state.posttestQAs.splice(idx, 1);
  saveDraft();
  renderPosttestQAs();
  renderLivePreview();
}

function updateWordMeter() {
  const text = (state.reviewText || "").trim();
  const words = text ? text.split(/\s+/).length : 0;
  const pct = Math.min(100, Math.round((words / 80) * 100));
  document.getElementById("wordCountLabel").textContent = `${words} kata`;
  document.getElementById("completenessLabel").textContent = `Kelengkapan: ${pct}%`;
  document.getElementById("completenessFill").style.width = `${pct}%`;
}

function formatTechnicalHtml(str) {
  return escapeHtml(str).replace(TECH_TERMS_REGEX, (m) => `<em>${m}</em>`);
}

const _AI_SPARKLE_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/></svg>';
const _AI_SPINNER_SVG = '<svg class="ai-btn-spin" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>';

function startAiLoading(cardId, btnId, loadingId, idleLabel) {
  const card = document.getElementById(cardId);
  const btn = document.getElementById(btnId);
  const box = document.getElementById(loadingId);
  const textEl = box ? box.querySelector(".ai-status-text") : null;
  const pctEl = box ? box.querySelector(".ai-status-percent") : null;
  const beamEl = box ? box.querySelector(".ai-progress-beam") : null;

  const setProgress = (percent, message) => {
    const pct = Math.max(0, Math.min(100, Number(percent) || 0));
    if (textEl && message) textEl.textContent = message;
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (beamEl) beamEl.style.width = `${pct}%`;
  };

  if (card) card.classList.add("is-loading");
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `${_AI_SPINNER_SVG}<span>Memproses AI...</span>`;
  }
  if (box) box.classList.add("active");
  setProgress(8, "Mengunggah foto…");

  const stop = () => {
    if (card) card.classList.remove("is-loading");
    if (box) box.classList.remove("active");
    if (beamEl) beamEl.style.width = "0%";
    if (pctEl) pctEl.textContent = "0%";
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = `${_AI_SPARKLE_SVG}<span>${idleLabel}</span>`;
    }
  };

  return { setProgress, stop };
}

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

async function callAiGenerateStream(payloadObj, onProgress) {
  const res = await fetch("/api/ai/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": getCsrfToken() },
    body: JSON.stringify({ ...payloadObj, stream: true }),
  });

  const ctype = res.headers.get("content-type") || "";
  if (!res.ok || !ctype.includes("ndjson") || !res.body) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.error || "Gagal generate konten AI.");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalData = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      const evt = JSON.parse(trimmed);
      if (evt.type === "progress") {
        onProgress(evt.percent, evt.message);
      } else if (evt.type === "result") {
        onProgress(100, evt.message || "Selesai");
        finalData = evt.data;
      } else if (evt.type === "error") {
        throw new Error(evt.error || "Gagal generate konten AI.");
      }
    }
  }

  if (!finalData) throw new Error("Respons AI tidak lengkap.");
  return finalData;
}

async function generateWithGeminiAI() {
  if (!window.USER_HAS_GEMINI_KEY) {
    showToast("Silakan isi Gemini API Key di menu Profil terlebih dahulu.", "error");
    if (typeof openProfileModal === "function") openProfileModal(true);
    return;
  }
  const aiUi = startAiLoading("aiCardResult", "aiGenerateBtn", "aiLoadingResult", "Generate dengan AI (Gemini)");
  try {
    const data = await callAiGenerateStream(
      {
        moduleKey: state.moduleKey,
        meetingNumber: state.meetingNumber,
        topicTitle: state.topicTitle,
        resultImages: state.resultImages,
        posttestImages: state.hasPosttest ? state.posttestImages : [],
        codeBlocks: state.codeBlocks,
        posttestCodeBlocks: state.hasPosttest ? state.posttestCodeBlocks : [],
      },
      aiUi.setProgress
    );

    if (Array.isArray(data.toolsMaterials) && data.toolsMaterials.length) {
      state.toolsMaterials = data.toolsMaterials;
    }
    if (Array.isArray(data.workSteps) && data.workSteps.length) {
      state.workSteps = data.workSteps;
    }
    if (Array.isArray(data.resultImageDescriptions)) {
      state.resultImages.forEach((img, i) => {
        if (data.resultImageDescriptions[i]) img.description = data.resultImageDescriptions[i];
      });
    }
    if (Array.isArray(data.codeBlockDescriptions)) {
      (state.codeBlocks || []).forEach((cb, i) => {
        if (data.codeBlockDescriptions[i]) cb.description = data.codeBlockDescriptions[i];
      });
    }
    if (Array.isArray(data.posttestImageDescriptions)) {
      state.posttestImages.forEach((img, i) => {
        if (data.posttestImageDescriptions[i]) img.description = data.posttestImageDescriptions[i];
      });
    }
    if (Array.isArray(data.posttestCodeBlockDescriptions)) {
      (state.posttestCodeBlocks || []).forEach((cb, i) => {
        if (data.posttestCodeBlockDescriptions[i]) cb.description = data.posttestCodeBlockDescriptions[i];
      });
    }
    if (data.analysisText) state.analysisText = data.analysisText;
    if (data.posttestAnalysis) state.posttestAnalysis = data.posttestAnalysis;
    if (data.reviewText) state.reviewText = data.reviewText;

    syncInputsFromState();
    renderAll();
    saveDraft();
    showToast("Konten laporan berhasil dibuat dengan Gemini AI!", "success");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    aiUi.stop();
  }
}

async function generatePosttestWithGeminiAI() {
  if (!window.USER_HAS_GEMINI_KEY) {
    showToast("Silakan isi Gemini API Key di menu Profil terlebih dahulu.", "error");
    if (typeof openProfileModal === "function") openProfileModal(true);
    return;
  }
  const aiUi = startAiLoading("aiCardPosttest", "aiPosttestBtn", "aiLoadingPosttest", "Generate Post-Test dengan AI (Gemini)");
  try {
    const data = await callAiGenerateStream(
      {
        mode: "posttest",
        moduleKey: state.moduleKey,
        meetingNumber: state.meetingNumber,
        topicTitle: state.topicTitle,
        posttestImages: state.hasPosttest ? state.posttestImages : [],
        posttestCodeBlocks: state.hasPosttest ? state.posttestCodeBlocks : [],
      },
      aiUi.setProgress
    );

    if (Array.isArray(data.posttestImageDescriptions)) {
      (state.posttestImages || []).forEach((img, i) => {
        if (data.posttestImageDescriptions[i]) img.description = data.posttestImageDescriptions[i];
      });
    }
    if (Array.isArray(data.posttestCodeBlockDescriptions)) {
      (state.posttestCodeBlocks || []).forEach((cb, i) => {
        if (data.posttestCodeBlockDescriptions[i]) cb.description = data.posttestCodeBlockDescriptions[i];
      });
    }
    if (data.posttestAnalysis) state.posttestAnalysis = data.posttestAnalysis;

    syncInputsFromState();
    renderAll();
    saveDraft();
    showToast("Keterangan & analisis Post-Test berhasil dibuat dengan AI!", "success");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    aiUi.stop();
  }
}

function formatCoverDate(rawDate) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(rawDate || "").trim());
  return m ? `${m[3]}-${m[2]}-${m[1]}` : String(rawDate || "").trim();
}

function renderLivePreview() {
  const sheet = document.getElementById("a4PreviewSheet");
  if (!sheet) return;
  const mod = MODULES_CONFIG[state.moduleKey];
  const pjRow = mod.needsPj ? `<div><strong>PJ Asisten:</strong> ${escapeHtml(state.pjAssistant || "-")}</div>` : "";
  const codeCount = (state.codeBlocks || []).length;
  const postCodeCount = (state.posttestCodeBlocks || []).length;
  const postQaCount = (state.posttestQAs || []).length;
  const toolsList = (state.toolsMaterials || []).length ? state.toolsMaterials : ["Laptop / PC", mod.tools];
  const stepsList = (state.workSteps || []).length ? state.workSteps : [`Menyiapkan ${mod.tools}`, `Melaksanakan materi ${state.topicTitle || "..."}`];

  sheet.innerHTML = `
    <div style="text-align:center; border-bottom:1px solid #e5e7eb; padding-bottom:10px; margin-bottom:10px;">
      <div class="a4-cover-title" style="font-size:13px;">LAPORAN PRAKTIKUM</div>
      <div style="font-size:12px; font-weight:700;">${escapeHtml(mod.name)}</div>
      <div style="font-size:11px; font-weight:700; margin-top:2px;">Materi</div>
      <div style="font-size:11px; font-weight:700;">${escapeHtml((state.topicTitle || "Judul Materi").toUpperCase())}</div>
      <div style="font-size:10px; font-weight:700; margin-top:2px;">${escapeHtml(state.dayName || "-")}, ${escapeHtml(formatCoverDate(state.execDate) || "-")} ${escapeHtml(state.execTime || "")}</div>
      <div style="margin:10px auto;">
        <img src="/static/img/logo-uad-thumb.webp" alt="Logo UAD" width="76" height="76" loading="lazy" decoding="async" style="width:76px; height:auto;" />
      </div>
      <div style="font-size:10px; margin-top:6px;">
        <div><strong>Disusun Oleh:</strong></div>
        <div>${escapeHtml(state.studentName || "-")}</div>
        <div>${escapeHtml(state.nim || "-")}</div>
      </div>
      <div style="font-size:9px; font-weight:700; color:#4b5563; margin-top:8px;">PROGRAM STUDI S1 INFORMATIKA • FAKULTAS TEKNOLOGI INDUSTRI • UNIVERSITAS AHMAD DAHLAN • 2026</div>
    </div>
    <div class="a4-sec-title">I. Pre Test</div>
    <p>${state.hasPretest ? `${state.pretestImages.length} foto terlampir (Gambar 1.1..), ${state.pretestQAs.length} blok soal.` : "Tidak ada sesi Pre-Test pada pertemuan ini."}</p>
    <div class="a4-sec-title">II. Hasil Praktikum</div>
    <p style="margin-bottom:4px;"><strong>A. Alat dan Bahan:</strong> ${escapeHtml(toolsList.join(", "))}</p>
    <p style="margin-bottom:4px;"><strong>B. Langkah Kerja:</strong> ${stepsList.length} langkah tercatat</p>
    <p style="margin-bottom:4px;"><strong>C. Implementasi/Screenshot:</strong> ${state.resultImages.length} gambar (Gambar 2.1 - 2.${Math.max(1, state.resultImages.length)})${codeCount ? `, ${codeCount} Kode Program` : ""}.</p>
    <p style="margin-bottom:4px;"><strong>D. Analisis Hasil:</strong> ${state.analysisText ? formatTechnicalHtml(state.analysisText).replace(/\n/g, "<br/>") : "<em>Analisis hasil akan tampil di sini...</em>"}</p>
    <div class="a4-sec-title">III. Post Test</div>
    <p>${state.hasPosttest ? `${state.posttestImages.length} foto Post-Test (Gambar 3.1..)${postCodeCount ? `, ${postCodeCount} Kode Program` : ""}, ${postQaCount} blok soal.` : "Tidak ada Post-Test."}</p>
    ${state.posttestAnalysis ? `<p><strong>Analisis hasil :</strong> ${formatTechnicalHtml(state.posttestAnalysis).replace(/\n/g, "<br/>")}</p>` : ""}
    <div class="a4-sec-title" style="font-size:11px;">Ulasan Praktikum</div>
    <p>${state.reviewText ? formatTechnicalHtml(state.reviewText).replace(/\n/g, "<br/>") : "<em>Ulasan / refleksi praktikum akan tampil di sini...</em>"}</p>
    <p style="font-size:11px; color:#6b7280; margin-top:8px;">File resmi: <strong>${escapeHtml(getOfficialFilename())}</strong></p>
  `;
}

function validateStep(step) {
  if (step === 1) {
    if (!state.nim.trim() || !state.studentName.trim() || !state.className.trim() || !state.topicTitle.trim() || !state.execDate || !state.execTime.trim()) {
      showToast("Lengkapi semua field wajib pada Profil & Modul.", "error");
      return false;
    }
    if (MODULES_CONFIG[state.moduleKey].needsPj && !state.pjAssistant.trim()) {
      showToast("Nama PJ Asisten Praktikum wajib diisi untuk modul ini.", "error");
      return false;
    }
  }
  if (step === 2) {
    if (state.hasPretest && state.pretestImages.length === 0) {
      showToast("Pre-Test aktif: unggah minimal 1 foto Pre-Test sebelum lanjut.", "error");
      return false;
    }
  }
  if (step === 3) {
    if (state.resultImages.length === 0) {
      showToast("Unggah minimal 1 foto Hasil Praktikum.", "error");
      return false;
    }
    const missingDesc = state.resultImages.some((img) => !(img.description || "").trim());
    if (missingDesc) {
      showToast("Setiap foto Hasil Praktikum wajib memiliki Keterangan / Langkah Kerja.", "error");
      return false;
    }
    if (!state.reviewText.trim()) {
      showToast("Ulasan Praktikum wajib diisi.", "error");
      return false;
    }
  }
  return true;
}

function goToStep(target) {
  if (target > currentStep && !validateStep(currentStep)) return;
  currentStep = target;
  for (let i = 1; i <= 5; i++) {
    document.getElementById(`step${i}`).style.display = i === currentStep ? "block" : "none";
    const stepEl = document.querySelector(`.step-item[data-step="${i}"]`);
    stepEl.classList.toggle("active", i === currentStep);
    stepEl.classList.toggle("done", i < currentStep);
  }
  document.getElementById("prevBtn").style.visibility = currentStep === 1 ? "hidden" : "visible";
  document.getElementById("nextBtn").style.display = currentStep === 5 ? "none" : "inline-flex";
  document.getElementById("stepCounter").textContent = `Langkah ${currentStep} dari 5`;

  if (currentStep === 5) renderReviewChecklist();
}

function nextStep() {
  if (currentStep < 5) goToStep(currentStep + 1);
}

function prevStep() {
  if (currentStep > 1) goToStep(currentStep - 1);
}

function renderReviewChecklist() {
  const list = document.getElementById("reviewChecklist");
  const reviewWords = (state.reviewText || "").trim().split(/\s+/).filter(Boolean).length;
  const allResultsDescribed = state.resultImages.length > 0 && state.resultImages.every((img) => (img.description || "").trim().length > 0);
  const checks = [
    { ok: Boolean(state.nim && state.studentName && state.topicTitle), label: "1. Kelengkapan Profil, Cover UAD 2026 & Modul terkonfirmasi" },
    { ok: !state.hasPretest || state.pretestImages.length > 0, label: "2. Bagian Pre Test lengkap (Rubrik Skor 5)" },
    { ok: allResultsDescribed, label: "3. Hasil Praktikum runtut & setiap gambar memiliki keterangan" },
    { ok: reviewWords >= 40, label: `4. Ulasan / Refleksi spesifik (${reviewWords} kata — target >= 40 kata untuk Skor 5)` },
    { ok: !state.hasPosttest || state.posttestImages.length > 0 || (state.posttestQAs || []).length > 0, label: "5. Bagian Post Test siap" },
  ];
  list.innerHTML = checks
    .map((c) => `<li class="${c.ok ? "ok" : "warn"}">${c.ok ? "✓" : "!"} <span>${c.label}</span></li>`)
    .join("");
  document.getElementById("officialFilenamePreview").textContent = getOfficialFilename();
}

async function generateDocx() {
  for (let s = 1; s <= 3; s++) {
    if (!validateStep(s)) {
      goToStep(s);
      return;
    }
  }
  const modal = document.getElementById("progressModal");
  modal.classList.add("show");
  document.getElementById("successCard").style.display = "none";

  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": getCsrfToken() },
      body: JSON.stringify(state),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Gagal membuat laporan.");
    }
    document.getElementById("generatedFilenameText").textContent = data.filename;
    const dl = document.getElementById("downloadDocxLink");
    dl.href = data.downloadUrl;
    dl.setAttribute("download", data.filename);
    document.getElementById("successCard").style.display = "block";
    showToast("Laporan .DOCX berhasil digenerate!", "success");
    loadHistory();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    modal.classList.remove("show");
  }
}

let historyItems = [];
let historyCurrentPage = 1;
const HISTORY_PAGE_SIZE = 5;

async function loadHistory() {
  const tbody = document.getElementById("historyTableBody");
  if (!tbody) return;
  try {
    const res = await fetch("/api/reports");
    if (!res.ok) return;
    const data = await res.json();
    historyItems = data.reports || [];
    historyCurrentPage = 1;
    renderHistoryPage(1);
  } catch (e) {
    // ignore
  }
}

function renderHistoryPage(page) {
  const tbody = document.getElementById("historyTableBody");
  const pagEl = document.getElementById("historyPagination");
  if (!tbody) return;

  if (!historyItems.length) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-muted);">Belum ada riwayat laporan.</td></tr>';
    if (pagEl) pagEl.innerHTML = "";
    return;
  }

  const totalItems = historyItems.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / HISTORY_PAGE_SIZE));
  historyCurrentPage = Math.min(Math.max(1, page), totalPages);

  const startIdx = (historyCurrentPage - 1) * HISTORY_PAGE_SIZE;
  const endIdx = Math.min(startIdx + HISTORY_PAGE_SIZE, totalItems);
  const pageSlice = historyItems.slice(startIdx, endIdx);

  tbody.innerHTML = pageSlice
    .map(
      (r) => `
      <tr>
        <td>${r.created_at}</td>
        <td><span class="history-mod-badge">${escapeHtml(r.module_name)}</span></td>
        <td>Pertemuan ${r.meeting_number}</td>
        <td>${escapeHtml(r.topic_title)}</td>
        <td><code>${escapeHtml(r.filename)}</code></td>
        <td><a class="btn btn-outline btn-sm" href="${r.downloadUrl}">Unduh Ulang</a></td>
      </tr>`
    )
    .join("");

  if (!pagEl) return;

  if (totalPages <= 1) {
    pagEl.innerHTML = `<div class="pagination-info">Menampilkan <strong>1–${totalItems}</strong> dari <strong>${totalItems}</strong> laporan</div>`;
    return;
  }

  const pages = [];
  for (let p = 1; p <= totalPages; p++) {
    if (p === 1 || p === totalPages || Math.abs(p - historyCurrentPage) <= 1) {
      pages.push(p);
    } else if (pages[pages.length - 1] !== "...") {
      pages.push("...");
    }
  }

  const pageButtons = pages
    .map((p) =>
      p === "..."
        ? `<span class="page-ellipsis">…</span>`
        : `<button type="button" class="page-btn ${p === historyCurrentPage ? "active" : ""}" onclick="renderHistoryPage(${p})">${p}</button>`
    )
    .join("");

  pagEl.innerHTML = `
    <div class="pagination-info">Menampilkan <strong>${startIdx + 1}–${endIdx}</strong> dari <strong>${totalItems}</strong> laporan</div>
    <div class="pagination-controls">
      <button type="button" class="page-btn" onclick="renderHistoryPage(${historyCurrentPage - 1})" ${historyCurrentPage === 1 ? "disabled" : ""}>← Prev</button>
      ${pageButtons}
      <button type="button" class="page-btn" onclick="renderHistoryPage(${historyCurrentPage + 1})" ${historyCurrentPage === totalPages ? "disabled" : ""}>Next →</button>
    </div>
  `;
}

function makeDemoImage(label, bgColor) {
  const canvas = document.createElement("canvas");
  canvas.width = 640;
  canvas.height = 360;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = bgColor;
  ctx.fillRect(0, 0, 640, 360);
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 4;
  ctx.strokeRect(20, 20, 600, 320);
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 24px sans-serif";
  ctx.fillText(label, 44, 175);
  ctx.font = "16px sans-serif";
  ctx.fillText("Simulasi Screenshot Praktikum LabTIF UAD", 44, 210);
  return canvas.toDataURL("image/png");
}

function fillExampleData() {
  state = {
    moduleKey: "kdjk",
    nim: "2400018042",
    studentName: document.getElementById("studentName").value || "Budi Santoso",
    meetingNumber: 3,
    className: "A",
    topicTitle: "Konfigurasi Routing Statis & Uji Ping Antar Router",
    dayName: "Rabu",
    execDate: new Date().toISOString().slice(0, 10),
    execTime: "07.00-10.00",
    pjAssistant: "",
    hasPretest: true,
    pretestImages: [
      {
        dataUrl: makeDemoImage("Pre-Test KDJK Pertemuan 3", "#1e3a8a"),
        title: "Skor Pre-Test Modul 3",
        description: "Hasil pengerjaan soal konsep IP address dan gateway sebelum praktikum.",
      },
    ],
    pretestQAs: [
      {
        question: "Apa fungsi default gateway pada konfigurasi jaringan?",
        answer: "Default gateway berfungsi sebagai jalur keluar menuju jaringan lain melalui router.",
      },
    ],
    resultImages: [
      {
        dataUrl: makeDemoImage("Topologi Cisco Packet Tracer", "#111827"),
        title: "Topologi Jaringan 2 Router & 2 Switch",
        description: "Merancang topologi pada Cisco Packet Tracer menggunakan 2 router, 2 switch, dan 4 PC client dengan subnet berbeda.",
      },
      {
        dataUrl: makeDemoImage("Hasil Uji Ping Sukses (Reply)", "#166534"),
        title: "Pengujian Koneksi Ping Antar Subnet",
        description: "Menjalankan perintah ping dari PC0 ke PC3 dan mendapatkan balasan reply tanpa packet loss.",
      },
    ],
    codeBlocks: [
      {
        title: "Konfigurasi Routing Statis Pada Router Cisco",
        code: "Router> enable\nRouter# configure terminal\nRouter(config)# ip route 192.168.2.0 255.255.255.0 10.0.0.2\nRouter(config)# end",
        description: "Perintah CLI untuk menambahkan rute statis menuju jaringan tujuan melalui alamat next-hop.",
      },
    ],
    toolsMaterials: ["Laptop / PC", "Cisco Packet Tracer"],
    workSteps: [
      "Merancang topologi jaringan dengan 2 router, 2 switch, dan 4 PC client pada Cisco Packet Tracer.",
      "Mengonfigurasi IP address dan subnet mask pada setiap interface router serta PC.",
      "Menambahkan entri static routing menggunakan perintah ip route pada kedua router.",
      "Melakukan pengujian konektivitas menggunakan perintah ping antar subnet.",
    ],
    analysisText:
      "Berdasarkan pengujian pada topologi 2 router, komunikasi antar subnet hanya dapat berjalan setelah tabel routing statis pada kedua router saling mengarah ke jaringan tujuan dan jaringan asal.",
    reviewText:
      "Pada praktikum kali ini dipelajari perancangan topologi jaringan menggunakan Cisco Packet Tracer dengan dua buah router dan dua switch. Setiap interface diberikan IP address sesuai alokasi subnet masing-masing.\n\nKendala yang sempat ditemui adalah status Request Timed Out saat pengujian awal karena tabel routing statis pada router kedua belum mengarah balik ke subnet asal. Solusinya adalah menambahkan rute balik menggunakan perintah ip route pada masing-masing router. Setelah diperbaiki, pengujian ping dari client menuju server berhasil dengan status reply 100%, membuktikan komunikasi protocol TCP/IP berjalan dengan baik.",
    hasPosttest: true,
    posttestImages: [
      {
        dataUrl: makeDemoImage("Post-Test KDJK Pertemuan 3", "#374151"),
        title: "Bukti Penyelesaian Post-Test",
        description: "Evaluasi akhir konfigurasi static routing dan verifikasi koneksi.",
      },
    ],
    posttestQAs: [
      {
        question: "Mengapa routing statis memerlukan konfigurasi dua arah (forward dan return route)?",
        answer: "Agar paket balasan (reply) dari jaringan tujuan mengetahui jalur kembali ke jaringan pengirim.",
      },
    ],
    posttestAnalysis:
      "Evaluasi Post-Test menunjukkan pemahaman terhadap konfigurasi ip route dua arah telah tercapai dengan hasil pengujian ping reply 100%.",
    referencesText: "LabTIF UAD. (2026). Modul Praktikum Komunikasi Data & Jaringan Komputer. Universitas Ahmad Dahlan.",
  };
  syncInputsFromState();
  renderAll();
  saveDraft();
  showToast("Data contoh berhasil diisikan ke seluruh 5 langkah!", "success");
}

function renderAll() {
  renderImageLists();
  updateWordMeter();
  renderLivePreview();
  if (currentStep === 5) renderReviewChecklist();
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// 5-Step Tutorial Overlay
const TUTORIAL_STEPS = [
  { title: "1. Pilih Modul & Profil", desc: "Pilih salah satu dari 4 modul aktif, lalu isi NIM, Nama, Pertemuan, Kelas, dan jadwal praktikum." },
  { title: "2. Dokumentasi Pre-Test", desc: "Unggah foto Pre-Test lewat drag-drop atau Ctrl+V. Jika tidak ada Pre-Test, matikan toggle." },
  { title: "3. Hasil & Ulasan Praktikum", desc: "Tambahkan foto langkah kerja (Gambar 2.1, 2.2...) dan tulis ulasan dengan meter kelengkapan." },
  { title: "4. Post-Test & Daftar Pustaka", desc: "Lampirkan bukti Post-Test (Gambar 3.1...) dan daftar pustaka bila diperlukan." },
  { title: "5. Review & Unduh .DOCX", desc: "Periksa pratinjau nama file resmi lalu klik Generate untuk mengunduh file Word terformat baku." },
];
let tutIndex = 0;

function openTutorial() {
  tutIndex = 0;
  renderTutorial();
  document.getElementById("tutorialModal").classList.add("show");
}

function closeTutorial() {
  document.getElementById("tutorialModal").classList.remove("show");
  localStorage.setItem(TUTORIAL_SEEN_KEY, "1");
}

function renderTutorial() {
  const item = TUTORIAL_STEPS[tutIndex];
  document.getElementById("tutBadge").textContent = `Langkah ${tutIndex + 1} / 5`;
  document.getElementById("tutTitle").textContent = item.title;
  document.getElementById("tutDesc").textContent = item.desc;
  document.getElementById("tutPrevBtn").style.visibility = tutIndex === 0 ? "hidden" : "visible";
  document.getElementById("tutNextBtn").textContent = tutIndex === 4 ? "Selesai" : "Lanjut";
}

function nextTutorial() {
  if (tutIndex < 4) {
    tutIndex++;
    renderTutorial();
  } else {
    closeTutorial();
  }
}

function prevTutorial() {
  if (tutIndex > 0) {
    tutIndex--;
    renderTutorial();
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadDraft();
  syncInputsFromState();
  bindInputs();
  renderAll();
  loadHistory();
  if (!localStorage.getItem(TUTORIAL_SEEN_KEY)) {
    openTutorial();
  }
});

/* ==========================================================================
   Tanya Milo — floating support menu + in-page AI chat.
   Pesan hanya hidup di halaman ini (tidak disimpan ke database).
   ========================================================================== */
const MILO_CHAT_FALLBACK =
  "Milo lagi nggak bisa jawab sekarang, coba lagi sebentar lagi atau chat Anca di WhatsApp lewat menu bantuan ya.";
const MILO_GREETING =
  "Halo! Gue Milo, asisten LabCraft-nya Anca 👋 Tanya apa aja soal LabCraft, gue bantuin.";
let miloGreeted = false;
let miloBusy = false;
let miloTypeTimer = null;
let miloTypeTarget = null;

function miloEl(id) {
  return document.getElementById(id);
}

function miloAddMessage(text, who) {
  const body = miloEl("miloChatBody");
  if (!body) return null;
  const div = document.createElement("div");
  div.className = "milo-msg " + who;
  div.textContent = text;
  body.appendChild(div);
  body.scrollTop = body.scrollHeight;
  return div;
}

function miloShowTyping() {
  const body = miloEl("miloChatBody");
  if (!body) return null;
  const div = document.createElement("div");
  div.className = "milo-msg milo typing";
  div.innerHTML = "<span></span><span></span><span></span>";
  body.appendChild(div);
  body.scrollTop = body.scrollHeight;
  return div;
}

/* Typewriter: balasan Milo muncul bertahap (~5ms/karakter efektif,
   3 huruf per tick). Pesan baru membatalkan animasi yang masih jalan
   dan menampilkan teks lamanya utuh. Fallback/error tetap muncul langsung. */
function miloTypeCancel(complete) {
  if (miloTypeTimer !== null) {
    clearInterval(miloTypeTimer);
    miloTypeTimer = null;
  }
  if (miloTypeTarget) {
    if (complete && miloTypeTarget.dataset.full) {
      miloTypeTarget.textContent = miloTypeTarget.dataset.full;
    }
    miloTypeTarget = null;
  }
}

function miloTypeMessage(text) {
  const body = miloEl("miloChatBody");
  if (!body) return null;
  miloTypeCancel(true);
  const div = miloAddMessage("", "milo");
  if (!div) return null;
  div.dataset.full = text;
  let i = 0;
  miloTypeTarget = div;
  miloTypeTimer = setInterval(() => {
    i += 3;
    div.textContent = text.slice(0, i);
    body.scrollTop = body.scrollHeight;
    if (i >= text.length) {
      clearInterval(miloTypeTimer);
      miloTypeTimer = null;
      miloTypeTarget = null;
    }
  }, 16);
  return div;
}

function miloCloseMenu() {
  const menu = miloEl("supportMenu");
  const fab = miloEl("supportFab");
  if (menu) menu.hidden = true;
  if (fab) fab.setAttribute("aria-expanded", "false");
}

function miloCloseChat() {
  const panel = miloEl("miloChatPanel");
  miloTypeCancel(true);
  if (panel) panel.hidden = true;
}

async function miloSend(text) {
  const input = miloEl("miloChatInput");
  const sendBtn = miloEl("miloChatSend");
  const msg = (text !== undefined && text !== null ? String(text) : input ? input.value : "").trim();
  if (!msg || miloBusy) return;
  miloTypeCancel(true);
  miloBusy = true;
  if (input) {
    input.value = "";
    input.disabled = true;
  }
  if (sendBtn) sendBtn.disabled = true;
  miloAddMessage(msg, "user");
  const typing = miloShowTyping();
  try {
    const res = await fetch("/api/milo/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": getCsrfToken() },
      body: JSON.stringify({ message: msg }),
    });
    const data = await res.json().catch(() => ({}));
    if (typing) typing.remove();
    if (res.ok && data.reply) {
      miloTypeMessage(data.reply);
    } else if (data && data.error) {
      miloAddMessage(data.error, "milo");
    } else {
      miloAddMessage(MILO_CHAT_FALLBACK, "milo");
    }
  } catch (err) {
    if (typing) typing.remove();
    miloAddMessage(MILO_CHAT_FALLBACK, "milo");
  } finally {
    miloBusy = false;
    if (input) input.disabled = false;
    if (sendBtn) sendBtn.disabled = false;
    if (input) input.focus();
  }
}

function miloBind() {
  const fab = miloEl("supportFab");
  const menu = miloEl("supportMenu");
  const panel = miloEl("miloChatPanel");
  if (!fab || !menu || !panel) return;
  fab.addEventListener("click", (e) => {
    e.stopPropagation();
    const willOpen = menu.hidden;
    miloCloseChat();
    menu.hidden = !willOpen;
    fab.setAttribute("aria-expanded", String(willOpen));
  });
  const miloBtn = miloEl("supportMiloBtn");
  if (miloBtn) {
    miloBtn.addEventListener("click", () => {
      miloCloseMenu();
      panel.hidden = false;
      if (!miloGreeted) {
        miloGreeted = true;
        miloTypeMessage(MILO_GREETING);
      }
      const input = miloEl("miloChatInput");
      if (input) input.focus();
    });
  }
  const closeBtn = miloEl("miloChatClose");
  if (closeBtn) closeBtn.addEventListener("click", miloCloseChat);
  const form = miloEl("miloChatForm");
  if (form) {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      miloSend();
    });
  }
  const chips = miloEl("miloChatChips");
  if (chips) {
    chips.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-q]");
      if (btn) miloSend(btn.getAttribute("data-q"));
    });
  }
  document.addEventListener("click", (e) => {
    if (!menu.hidden && !e.target.closest(".support-fab-wrap")) {
      miloCloseMenu();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      miloCloseMenu();
      miloCloseChat();
    }
  });
}

document.addEventListener("DOMContentLoaded", miloBind);
