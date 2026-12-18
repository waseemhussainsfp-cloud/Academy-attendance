import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import datetime, date
import os, json, hmac, re, copy, html
from io import BytesIO
from urllib.parse import quote

# ─── PAGE CONFIG ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AL SHAHEED ACADEMY",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
  html, body, [data-testid="stAppViewContainer"], [data-testid="stHeader"] { background:#ffffff; }
  .block-container { padding: 1rem 0.9rem 4rem; max-width: 1100px; }
  footer { visibility: hidden; }
  .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
    min-height: 46px; border-radius: 10px; font-weight: 600;
  }
  [data-testid="stTabs"] button { font-size: 0.95rem; padding: 10px 12px; }
  .cards { display:grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr));
           gap:10px; margin:6px 0 14px; }
  .card { background:#f7f9fc; border:1px solid #e3e8f0; border-radius:14px;
          padding:14px 8px; text-align:center; }
  .card .num { font-size:1.9rem; font-weight:800; line-height:1.1; }
  .card .lbl { font-size:0.82rem; color:#5b6575; margin-top:4px; }
  .sec-header { font-size:1.15rem; font-weight:700; color:#1a1a2e;
                border-left:5px solid #1f6feb; padding-left:10px; margin:18px 0 10px; }
  .person { border:1px solid #e3e8f0; border-radius:14px; padding:12px 14px; margin:8px 0;
            background:#ffffff; box-shadow:0 1px 3px rgba(0,0,0,.05); }
  .person .nm { font-weight:700; font-size:1.02rem; color:#1a1a2e; }
  .person .sub { color:#5b6575; font-size:0.85rem; margin:2px 0 8px; }
  .person .actions a { display:inline-block; padding:9px 14px; border-radius:10px;
                       font-weight:600; text-decoration:none; margin:0 8px 4px 0; font-size:0.92rem; }
  .a-call { background:#e8f1ff; color:#1f6feb !important; }
  .a-wa   { background:#e6f8ec; color:#168a3a !important; }
  .badge { display:inline-block; padding:2px 10px; border-radius:20px; font-size:0.8rem;
           font-weight:700; background:#fdecec; color:#c62828; margin-left:6px; }
</style>
""", unsafe_allow_html=True)

# ─── CONSTANTS ─────────────────────────────────────────────────────────────────
ATT_FILE       = "attendance_data.json"   # used only when running locally
SETTINGS_FILE  = "settings_data.json"     # used only when running locally
SHEET_TAB      = "Attendance"
SETTINGS_TAB   = "Settings"
MAX_CLASSES    = 60
DEFAULT_SETTINGS = {
    "batches": ["Power BI", "German", "Video Editing", "Data Analysis"],
    "classes": {"Power BI": 10, "German": 24, "Video Editing": 10, "Data Analysis": 10},
    "dates": {},
    "cert": {"completion": 70, "participant": 30, "min_classes": 3},
    "low_att": 70,
}
STANDARD_HEADERS = [
    "Timestamp", "S.no", "Student Name", "Father Name", "Gender", "Age Group",
    "Are you from a martyr’s family? If yes, please provide the Shaheed’s name and date of martyrdom.",
    "City Name", "Area Name of the City where you live.", "Residential address",
    "Academic Qualification",
    "Name of Institution (current or where last degree was obtained – school, college, or university)",
    "Matriculation Grade", "Intermediate Grade", "Bachelor Grade", "Masters Grade", "Mphil Grade",
    "Company name if you have done internship/Job or currently working there.",
    "Professional Experience of Job / Internship.",
    "Briefly explain how this course will help you in your career and professional goals.",
    "Briefly explain how this course is relevant to your job?",
    "Contact\n Number", "Parents Contact Number",
    "Do you have your personal laptop or computer system at home?",
    "Mention the IT courses which you have done till date along with the institute name.(If any)",
]

try:
    from zoneinfo import ZoneInfo
    PK = ZoneInfo("Asia/Karachi")
except Exception:
    PK = None

def now_pk():
    return datetime.now(PK) if PK else datetime.now()

def today_pk():
    return now_pk().date()

def esc(x):
    return html.escape(str(x))

def cards_html(items):
    out = "".join(
        f'<div class="card"><div class="num" style="color:{c};">{v}</div>'
        f'<div class="lbl">{esc(l)}</div></div>' for v, l, c in items)
    return f'<div class="cards">{out}</div>'

def set_flash(msg):
    st.session_state["_flash"] = msg

def show_flash():
    if "_flash" in st.session_state:
        st.success(st.session_state.pop("_flash"))

def same(a, b):
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))

# ─── LOGIN (admin + optional teacher) ─────────────────────────────────────────
# Secrets: app_password (admin, sees everything), teacher_password (optional,
# sees only the Attendance tab). If no password is set (local run) -> admin.
def login():
    try:
        admin_pw = str(st.secrets["app_password"])
    except Exception:
        return "admin"
    if st.session_state.get("role"):
        return st.session_state["role"]
    try:
        teacher_pw = str(st.secrets["teacher_password"])
    except Exception:
        teacher_pw = None
    st.markdown("<h2 style='text-align:center;margin-top:10vh'>🎓 Al Shaheed Academy</h2>",
                unsafe_allow_html=True)
    st.caption("Please enter the password to continue")
    with st.form("login"):
        pw = st.text_input("Password", type="password")
        ok = st.form_submit_button("Login", type="primary", width="stretch")
    if ok:
        if same(pw, admin_pw):
            st.session_state["role"] = "admin"
            st.rerun()
        elif teacher_pw and same(pw, teacher_pw):
            st.session_state["role"] = "teacher"
            st.rerun()
        else:
            st.error("❌ Wrong password")
    return None

role = login()
if not role:
    st.stop()
st.session_state.setdefault("ver", 0)

# ─── STORAGE (Google Sheets online, JSON files locally) ───────────────────────
def _use_sheets():
    try:
        return "gcp_service_account" in st.secrets and "sheet_id" in st.secrets
    except Exception:
        return False

@st.cache_resource
def get_spreadsheet():
    import gspread
    from google.oauth2.service_account import Credentials
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]), scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(st.secrets["sheet_id"])

@st.cache_resource
def get_tab(tab_name, cols=12):
    import gspread
    sh = get_spreadsheet()
    try:
        return sh.worksheet(tab_name)
    except gspread.WorksheetNotFound:
        return sh.add_worksheet(title=tab_name, rows=1000, cols=cols)

def _write_rows(ws, rows, trim=False):
    """Safe write: update first (never clear first), then trim leftovers."""
    from gspread.utils import rowcol_to_a1
    need_r = len(rows) + 20
    need_c = max(len(r) for r in rows)
    if ws.row_count < need_r or ws.col_count < need_c:
        ws.resize(rows=max(ws.row_count, need_r), cols=max(ws.col_count, need_c))
    old = len(ws.get_all_values()) if trim else 0
    ws.update(range_name="A1", values=rows)
    if trim and old > len(rows):
        ws.batch_clear([f"A{len(rows)+1}:{rowcol_to_a1(old, need_c)}"])

def _pad(vals):
    vals = list(vals)[:MAX_CLASSES]
    return vals + [""] * (MAX_CLASSES - len(vals))

# attendance ------------------------------------------------------------------
def _read_att_sheet():
    rows = get_tab(SHEET_TAB, MAX_CLASSES + 2).get_all_values()
    data = {}
    for r in rows[1:]:
        if len(r) < 2 or not r[0] or not r[1]:
            continue
        data.setdefault(r[0], {})[r[1]] = _pad(r[2:])
    return data

def _write_att_sheet(data):
    header = ["Batch", "Student Name"] + [f"Class {i}" for i in range(1, MAX_CLASSES + 1)]
    rows = [header]
    for batch, studs in data.items():
        for name, vals in studs.items():
            rows.append([batch, name] + _pad(vals))
    _write_rows(get_tab(SHEET_TAB, MAX_CLASSES + 2), rows)

def _read_att_json():
    if os.path.exists(ATT_FILE):
        with open(ATT_FILE) as f:
            raw = json.load(f)
        return {b: {k: _pad(v) for k, v in studs.items()} for b, studs in raw.items()}
    return {}

def _write_att_json(data):
    with open(ATT_FILE, "w") as f:
        json.dump(data, f, indent=2)

def read_att_storage():
    try:
        return _read_att_sheet() if _use_sheets() else _read_att_json()
    except Exception as e:
        st.error(f"Could not load attendance: {e}")
        st.stop()

def load_att():
    if "att_cache" not in st.session_state:
        st.session_state["att_cache"] = read_att_storage()
    return st.session_state["att_cache"]

def update_attendance(changes):
    """changes = [(batch_key, student_key, class_index, 'P'/'A'/'')].
    Re-reads the latest data first so two people saving different classes
    don't overwrite each other."""
    data = read_att_storage()
    for bkey, key, cidx, val in changes:
        studs = data.setdefault(bkey, {})
        studs.setdefault(key, [""] * MAX_CLASSES)[cidx] = val
    try:
        if _use_sheets():
            _write_att_sheet(data)
        else:
            _write_att_json(data)
    except Exception as e:
        st.error(f"Could not save attendance: {e}")
        st.stop()
    st.session_state["att_cache"] = data

# settings --------------------------------------------------------------------
def _settings_to_rows(s):
    rows = [["key", "value"], ["batches", json.dumps(s["batches"], ensure_ascii=False)]]
    for b, n in s["classes"].items():
        rows.append([f"classes|{b}", str(n)])
    for b, d in s["dates"].items():
        for n, v in d.items():
            if v:
                rows.append([f"date|{b}|{n}", v])
    for k, v in s["cert"].items():
        rows.append([f"cert|{k}", str(v)])
    rows.append(["low_att", str(s["low_att"])])
    return rows

def _rows_to_settings(rows):
    s = copy.deepcopy(DEFAULT_SETTINGS)
    for r in rows[1:]:
        if len(r) < 2:
            continue
        k, v = r[0], r[1]
        try:
            if k == "batches":
                s["batches"] = json.loads(v)
            elif k.startswith("classes|"):
                s["classes"][k.split("|", 1)[1]] = int(v)
            elif k.startswith("date|"):
                _, b, n = k.split("|")
                s["dates"].setdefault(b, {})[n] = v
            elif k.startswith("cert|"):
                s["cert"][k.split("|", 1)[1]] = int(v)
            elif k == "low_att":
                s["low_att"] = int(v)
        except Exception:
            continue
    return s

def load_settings():
    if "settings" not in st.session_state:
        try:
            if _use_sheets():
                rows = get_tab(SETTINGS_TAB, 4).get_all_values()
                s = _rows_to_settings(rows) if rows else copy.deepcopy(DEFAULT_SETTINGS)
            elif os.path.exists(SETTINGS_FILE):
                with open(SETTINGS_FILE) as f:
                    s = _rows_to_settings(json.load(f))
            else:
                s = copy.deepcopy(DEFAULT_SETTINGS)
        except Exception as e:
            st.error(f"Could not load settings: {e}")
            st.stop()
        st.session_state["settings"] = s
    return st.session_state["settings"]

def save_settings(s):
    try:
        rows = _settings_to_rows(s)
        if _use_sheets():
            _write_rows(get_tab(SETTINGS_TAB, 4), rows, trim=True)
        else:
            with open(SETTINGS_FILE, "w") as f:
                json.dump(rows, f)
        st.session_state["settings"] = s
    except Exception as e:
        st.error(f"Could not save settings: {e}")
        st.stop()

S = load_settings()

def auto_backup(force=False):
    """Keeps a daily copy of the Attendance tab (last 7 kept)."""
    if not _use_sheets():
        return "Backups need Google Sheets."
    if not force and st.session_state.get("backup_checked"):
        return None
    st.session_state["backup_checked"] = True
    try:
        sh = get_spreadsheet()
        name = f"Backup {now_pk().strftime('%Y-%m-%d')}"
        titles = [w.title for w in sh.worksheets()]
        if SHEET_TAB not in titles:
            return "No attendance tab to back up yet."
        if name in titles:
            return f"Today's backup already exists ({name})."
        sh.duplicate_sheet(sh.worksheet(SHEET_TAB).id, new_sheet_name=name)
        backups = sorted([t for t in titles if t.startswith("Backup ")] + [name])
        for old in backups[:-7]:
            sh.del_worksheet(sh.worksheet(old))
        return f"Backup created: {name}"
    except Exception as e:
        return f"Backup failed: {e}"

if role == "admin":
    auto_backup()

# ─── DATA CLEANING ─────────────────────────────────────────────────────────────
def norm_academic(v):
    v = str(v).strip().lower()
    if v in ("nan", "none", ""):             return "Unknown"
    if "mphil" in v or "m.phil" in v:        return "MPhil"
    if "master" in v:                         return "Masters"
    if any(x in v for x in ("bachelor", "b.sc", "bba", "graduation", "undergraduate", "under graduate")): return "Bachelors"
    if any(x in v for x in ("intermediate", "inter", "fa", "fsc", "f.sc")): return "Intermediate"
    if "matric" in v or "metric" in v:        return "Matric"
    if "diploma" in v or "dae" in v:          return "Diploma/DAE"
    if "school" in v:                         return "School"
    return str(v).strip().title()

def is_martyr(v):
    v = str(v).strip().lower()
    return "No" if v in ("no", "nan", "none", "n/a", "") else "Yes"

def norm_city(v):
    v = str(v).strip().lower()
    if v in ("nan", "none", ""): return "Unknown"
    if "karachi" in v or "karchi" in v: return "Karachi"
    return str(v).strip().title()

def norm_exp(v):
    v = str(v).strip().lower()
    if v in ("nan", "none", "", "not applicable", "no"): return "No Experience"
    return str(v).strip().title()

def canon_name(c):
    """Maps a column heading to the app's standard column name (or None)."""
    cl = str(c).lower().replace("\n", " ").strip()
    if cl in ("s.no", "s no", "sno"):                          return "S.No"
    if "student name" in cl:                                   return "Student Name"
    if "father name" in cl:                                    return "Father Name"
    if "gender" in cl:                                         return "Gender"
    if "age group" in cl:                                      return "Age Group"
    if "martyr" in cl:                                         return "Martyr Family"
    if "city name" in cl:                                      return "City"
    if "area name" in cl:                                      return "Area"
    if "residential address" in cl:                            return "Address"
    if "academic qualification" in cl:                         return "Academic Qualification"
    if "name of institution" in cl:                            return "Institution"
    if "matriculation grade" in cl:                            return "Matric Grade"
    if "intermediate grade" in cl:                             return "Inter Grade"
    if "bachelor grade" in cl:                                 return "Bachelor Grade"
    if "masters grade" in cl:                                  return "Masters Grade"
    if "mphil grade" in cl:                                    return "MPhil Grade"
    if "company name" in cl:                                   return "Company"
    if "professional experience" in cl:                        return "Experience"
    if "help you in your career" in cl:                        return "Career Goals"
    if "relevant to your job" in cl:                           return "Job Relevance"
    if "parents contact" in cl:                                return "Parents Contact"
    if "contact" in cl and "parent" not in cl:                 return "Contact"
    if "laptop" in cl or "computer system" in cl:              return "Has Laptop"
    if "it courses" in cl:                                     return "IT Courses Done"
    if "timestamp" in cl:                                      return "Timestamp"
    return None

def preprocess(df, batch_name):
    df = df.copy()
    df["Batch"] = batch_name
    rename = {}
    for c in df.columns:
        n = canon_name(c)
        if n and n not in rename.values():
            rename[c] = n
    df = df.rename(columns=rename)
    if "Academic Qualification" in df.columns:
        df["Academic Qualification"] = df["Academic Qualification"].apply(norm_academic)
    if "Martyr Family" in df.columns:
        df["Martyr Family"] = df["Martyr Family"].apply(is_martyr)
    if "Gender" in df.columns:
        df["Gender"] = (df["Gender"].astype(str).str.strip().str.title()
                        .replace({"Nan": "Unknown", "None": "Unknown", "": "Unknown"}))
    if "City" in df.columns:
        df["City"] = df["City"].apply(norm_city)
    if "Experience" in df.columns:
        df["Experience"] = df["Experience"].apply(norm_exp)
    if "S.No" not in df.columns:
        df.insert(0, "S.No", range(1, len(df) + 1))
    return df

def add_keys(df):
    """Unique key per student. Same names get '(#S.No)' so attendance never mixes."""
    names = df["Student Name"].fillna("Unknown").astype(str)
    dup = names.duplicated(keep=False)
    snos = df["S.No"].astype(str)
    df["Key"] = [f"{n} (#{s})" if d else n for n, s, d in zip(names, snos, dup)]
    return df

@st.cache_data
def load_excel(file_bytes):
    return pd.read_excel(BytesIO(file_bytes))

@st.cache_data(ttl=300, show_spinner=False)
def load_batch_tab(tab_name):
    """Reads a batch's student data from its tab in the Google Sheet."""
    import gspread
    try:
        ws = get_spreadsheet().worksheet(tab_name)
    except gspread.WorksheetNotFound:
        return None
    rows = ws.get_all_values()
    if len(rows) < 2:
        return None
    header = [h.strip() for h in rows[0]]
    df = pd.DataFrame(rows[1:], columns=header)
    df = df.loc[:, [c != "" for c in df.columns]]
    df = df[(df != "").any(axis=1)]
    return df.reset_index(drop=True)

def clean_phone(v):
    s = str(v).strip()
    if s.lower() in ("", "nan", "none"):
        return ""
    s = re.split(r"[,/;]", s)[0].strip()
    if re.fullmatch(r"\d+(\.\d+)?([eE][+-]?\d+)?", s):
        try: s = str(int(float(s)))
        except Exception: pass
    d = re.sub(r"\D", "", s)
    if not d: return ""
    if d.startswith("0092"): d = d[2:]
    if d.startswith("92") and len(d) >= 12: return d
    if d.startswith("0") and len(d) == 11: return "92" + d[1:]
    if d.startswith("3") and len(d) == 10: return "92" + d
    return d

def contact_links(contact, msg):
    ph = clean_phone(contact)
    if not ph:
        return '<span class="sub">No number saved</span>'
    wa = f"https://wa.me/{ph}?text={quote(msg)}"
    return (f'<a class="a-call" href="tel:+{ph}">📞 Call</a>'
            f'<a class="a-wa" href="{wa}" target="_blank">💬 WhatsApp</a>')

# ─── ATTENDANCE HELPERS ────────────────────────────────────────────────────────
def n_classes(batch):
    return max(1, min(MAX_CLASSES, int(S["classes"].get(batch, 10))))

def parse_iso(s):
    try: return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception: return None

def class_date(batch, idx):
    return S["dates"].get(batch, {}).get(str(idx + 1), "")

def class_label(batch, idx):
    d = parse_iso(class_date(batch, idx))
    return f"Class {idx+1}" + (f" · {d.strftime('%d %b')}" if d else "")

def ensure_students(att_b, keys):
    for k in keys:
        if k not in att_b:
            att_b[k] = [""] * MAX_CLASSES
        elif len(att_b[k]) < MAX_CLASSES:
            att_b[k] = _pad(att_b[k])

def held_classes(att_b, keys, n):
    return [j for j in range(n) if any(att_b.get(k, [""] * MAX_CLASSES)[j] in ("P", "A") for k in keys)]

def student_stats(att_b, keys, n):
    held = held_classes(att_b, keys, n)
    out = []
    for k in keys:
        av = att_b.get(k, [""] * MAX_CLASSES)[:n]
        p, a = av.count("P"), av.count("A")
        out.append({"Key": k, "Present": p, "Absent": a, "Not Marked": n - p - a,
                    "Pct Total": round(p / n * 100, 1),
                    "Pct Held": round(p / len(held) * 100, 1) if held else None})
    return pd.DataFrame(out), held

def cert_category(present, pct_total, cfg):
    if present <= cfg["min_classes"]:  return "Not eligible"
    if pct_total >= cfg["completion"]: return "Completion"
    if pct_total <= cfg["participant"]: return "Participant"
    return "Needs review"

def csv_bytes(df):
    return df.to_csv(index=False).encode("utf-8-sig")

# ─── SIDEBAR ───────────────────────────────────────────────────────────────────
uploads = {}
st.sidebar.title("🎓 Menu")
if role == "admin":
    if _use_sheets() and st.sidebar.button("🔄 Refresh data from Google Sheet", width="stretch"):
        load_batch_tab.clear()
        for k in ("att_cache", "settings"):
            st.session_state.pop(k, None)
        st.rerun()
    with st.sidebar.expander("📂 Upload Excel (optional backup)"):
        for b in S["batches"]:
            uploads[b] = st.file_uploader(f"{b} Batch", type=["xlsx", "xls"], key=f"up_{b}")
if "role" in st.session_state and st.sidebar.button("Log out", width="stretch"):
    st.session_state.clear()
    st.rerun()

dfs, batch_labels = [], []
for label in S["batches"]:
    up, raw = uploads.get(label), None
    if up:
        raw = load_excel(up.getvalue())
    elif _use_sheets():
        try:
            raw = load_batch_tab(label)
        except Exception as e:
            st.sidebar.error(f"Could not read '{label}' tab: {e}")
    if raw is not None and len(raw) > 0:
        d = preprocess(raw, label)
        if "Student Name" not in d.columns:
            st.sidebar.error(f"'{label}' has no 'Student Name' column")
            continue
        dfs.append(add_keys(d))
        batch_labels.append(label)

if dfs:
    df_all = pd.concat(dfs, ignore_index=True)
else:
    df_all = pd.DataFrame(columns=["Batch", "Student Name", "Key"])
for c in ["Gender", "Academic Qualification", "Martyr Family", "City", "Experience"]:
    if c not in df_all.columns:
        df_all[c] = "Unknown"
    df_all[c] = df_all[c].fillna("Unknown").replace("", "Unknown")
for c in ["Contact", "Father Name", "Parents Contact", "S.No"]:
    if c not in df_all.columns:
        df_all[c] = ""

NO_DATA = ("No student data found yet. Add a tab for each batch in your Google Sheet "
           "(tab names must match the batch names), or use ➕ Add Student.")

# ─── HEADER ────────────────────────────────────────────────────────────────────
st.title("🎓 Al Shaheed Academy")
st.caption(f"{now_pk().strftime('%A, %d %B %Y · %I:%M %p')}")

# ══════════════════════════════════════════════════════════════════════════════
# DASHBOARD
# ══════════════════════════════════════════════════════════════════════════════
def render_dashboard():
    if df_all.empty:
        st.info(NO_DATA); return

    with st.expander("🔍 Filters", expanded=False):
        fc1, fc2 = st.columns(2)
        batch_f  = fc1.multiselect("Batch", batch_labels, default=batch_labels)
        g_opts   = sorted(df_all["Gender"].dropna().unique().tolist())
        gender_f = fc2.multiselect("Gender", g_opts, default=g_opts)
        q_opts   = sorted(df_all["Academic Qualification"].dropna().unique().tolist())
        qual_f   = fc1.multiselect("Qualification", q_opts, default=q_opts)
        martyr_f = fc2.multiselect("Martyr Family", ["Yes", "No"], default=["Yes", "No"])

    df_f = df_all.copy()
    if batch_f:  df_f = df_f[df_f["Batch"].isin(batch_f)]
    if gender_f: df_f = df_f[df_f["Gender"].isin(gender_f)]
    if qual_f:   df_f = df_f[df_f["Academic Qualification"].isin(qual_f)]
    if martyr_f: df_f = df_f[df_f["Martyr Family"].isin(martyr_f)]

    st.markdown('<div class="sec-header">📈 Overview</div>', unsafe_allow_html=True)
    st.markdown(cards_html([
        (len(df_f), "Total Students", "#1f6feb"),
        (int((df_f["Gender"] == "Male").sum()), "👨 Male", "#2ca02c"),
        (int((df_f["Gender"] == "Female").sum()), "👩 Female", "#d6409f"),
        (int((df_f["Martyr Family"] == "Yes").sum()), "🌟 Martyr Family", "#ff7f0e"),
    ]), unsafe_allow_html=True)

    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown("**👥 Gender Distribution**")
        gd = df_f["Gender"].value_counts().reset_index()
        gd.columns = ["Gender", "Count"]
        fig = px.pie(gd, names="Gender", values="Count", hole=0.45, template="plotly_white",
                     color_discrete_map={"Male": "#1f6feb", "Female": "#d6409f"})
        fig.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=10))
        st.plotly_chart(fig, width="stretch")
    with ch2:
        st.markdown("**🎓 Academic Qualification**")
        qd = df_f["Academic Qualification"].value_counts().reset_index()
        qd.columns = ["Qualification", "Count"]
        fig2 = px.bar(qd, x="Count", y="Qualification", orientation="h", template="plotly_white",
                      color="Qualification", color_discrete_sequence=px.colors.qualitative.Bold, text="Count")
        fig2.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=10),
                           showlegend=False, yaxis_title="", xaxis_title="")
        fig2.update_traces(textposition="outside")
        st.plotly_chart(fig2, width="stretch")

    ch3, ch4 = st.columns(2)
    with ch3:
        st.markdown("**💼 Professional Experience**")
        ed = df_f["Experience"].value_counts().head(8).reset_index()
        ed.columns = ["Experience", "Count"]
        fig3 = px.bar(ed, x="Count", y="Experience", orientation="h", template="plotly_white",
                      color="Experience", color_discrete_sequence=px.colors.qualitative.Pastel, text="Count")
        fig3.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=10),
                           showlegend=False, xaxis_title="", yaxis_title="")
        fig3.update_traces(textposition="outside")
        st.plotly_chart(fig3, width="stretch")
    with ch4:
        st.markdown("**🌟 Martyr Family by Gender**")
        md = df_f.groupby(["Gender", "Martyr Family"]).size().reset_index(name="Count")
        fig4 = px.bar(md, x="Gender", y="Count", color="Martyr Family", barmode="group",
                      template="plotly_white", text="Count",
                      color_discrete_map={"Yes": "#ff7f0e", "No": "#aec7e8"})
        fig4.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=10),
                           xaxis_title="", yaxis_title="")
        fig4.update_traces(textposition="outside")
        st.plotly_chart(fig4, width="stretch")

    # attendance overview ------------------------------------------------------
    st.markdown('<div class="sec-header">✅ Attendance Overview</div>', unsafe_allow_html=True)
    attendance = load_att()
    rows = []
    for b in batch_labels:
        keys = df_all[df_all["Batch"] == b]["Key"].tolist()
        att_b = attendance.setdefault(b.replace(" ", "_"), {})
        ensure_students(att_b, keys)
        n = n_classes(b)
        held = held_classes(att_b, keys, n)
        total_p = sum(att_b[k][:n].count("P") for k in keys)
        avg = round(total_p / (len(held) * len(keys)) * 100, 1) if held and keys else None
        rows.append({"Batch": b, "Students": len(keys), "Classes Planned": n,
                     "Classes Held": len(held), "Avg Attendance %": avg})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True,
                 column_config={"Avg Attendance %": st.column_config.ProgressColumn(
                     "Avg Attendance %", min_value=0, max_value=100, format="%.0f%%")})
    pick = st.selectbox("Attendance trend for", batch_labels, key="dash_trend")
    keys = df_all[df_all["Batch"] == pick]["Key"].tolist()
    att_b = attendance[pick.replace(" ", "_")]
    held = held_classes(att_b, keys, n_classes(pick))
    if held and keys:
        trend = pd.DataFrame({
            "Class": [class_label(pick, j) for j in held],
            "Present %": [round(sum(att_b[k][j] == "P" for k in keys) / len(keys) * 100) for j in held]})
        figt = px.bar(trend, x="Class", y="Present %", text="Present %", template="plotly_white")
        figt.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=10), xaxis_title="",
                           yaxis=dict(range=[0, 105]))
        figt.update_traces(marker_color="#1f6feb", textposition="outside")
        st.plotly_chart(figt, width="stretch")
    else:
        st.caption("No attendance marked yet for this batch.")

    st.markdown('<div class="sec-header">🏙️ City-wise Students</div>', unsafe_allow_html=True)
    cd = df_f["City"].value_counts().reset_index()
    cd.columns = ["City", "Students"]
    st.dataframe(cd, width="stretch", hide_index=True)

    st.markdown('<div class="sec-header">📋 Student List</div>', unsafe_allow_html=True)
    srch = st.text_input("🔎 Search student name", key="dash_search")
    disp = [c for c in ["S.No", "Batch", "Student Name", "Father Name", "Gender",
                        "Academic Qualification", "City", "Area", "Contact", "Parents Contact",
                        "Martyr Family", "Experience", "Institution"] if c in df_f.columns]
    df_show = df_f[disp].copy()
    if srch:
        df_show = df_show[df_show["Student Name"].str.contains(srch, case=False, na=False, regex=False)]
    st.dataframe(df_show, width="stretch", hide_index=True, height=420)
    st.caption(f"Showing {len(df_show)} of {len(df_f)} students")
    st.download_button("⬇️ Download student list (CSV)", csv_bytes(df_f),
                       "students.csv", "text/csv", width="stretch")

# ══════════════════════════════════════════════════════════════════════════════
# ATTENDANCE
# ══════════════════════════════════════════════════════════════════════════════
def render_attendance():
    show_flash()
    if not batch_labels:
        st.info(NO_DATA); return

    batch = st.selectbox("📚 Batch", batch_labels, key="att_batch")
    n = n_classes(batch)
    bkey = batch.replace(" ", "_")
    df_b = df_all[df_all["Batch"] == batch].reset_index(drop=True)
    keys = df_b["Key"].tolist()
    attendance = load_att()
    att_b = attendance.setdefault(bkey, {})
    ensure_students(att_b, keys)
    held = held_classes(att_b, keys, n)

    cidx = st.selectbox("📖 Class", list(range(n)), index=min(len(held), n - 1),
                        format_func=lambda i: class_label(batch, i), key=f"att_cls_{bkey}_{n}")
    stored = parse_iso(class_date(batch, cidx))
    cdate = st.date_input("📅 Class date", value=stored or today_pk(),
                          key=f"cdate_{bkey}_{cidx}", format="DD/MM/YYYY")
    if not stored:
        st.caption("Date not saved yet. It is saved when you press Save Attendance.")

    def bulk(val):
        update_attendance([(bkey, k, cidx, val) for k in keys])
        st.session_state["ver"] += 1
        st.rerun()

    b1, b2, b3 = st.columns(3)
    if b1.button("✅ All Present", width="stretch"): bulk("P")
    if b2.button("❌ All Absent", width="stretch"): bulk("A")
    if b3.button("🗑️ Clear", width="stretch"): bulk("")

    srch = st.text_input("🔎 Search student", key=f"att_search_{bkey}")
    df_ed = pd.DataFrame({"Student": keys, "Status": [att_b[k][cidx] for k in keys]})
    if srch:
        df_ed = df_ed[df_ed["Student"].str.contains(srch, case=False, na=False, regex=False)]

    edited = st.data_editor(
        df_ed, hide_index=True, width="stretch",
        height=min(620, 38 * len(df_ed) + 42),
        column_config={
            "Student": st.column_config.TextColumn("Student", width="large"),
            "Status": st.column_config.SelectboxColumn("Status (P / A)", options=["P", "A", ""], width="small"),
        },
        disabled=["Student"], key=f"ed_{bkey}_{cidx}_{st.session_state['ver']}")

    vals = edited["Status"].fillna("").astype(str).str.strip().tolist()
    p, a = vals.count("P"), vals.count("A")
    st.markdown(cards_html([(p, "✅ Present", "#2ca02c"), (a, "❌ Absent", "#d62728"),
                            (len(vals) - p - a, "⏳ Not marked", "#8a94a6")]), unsafe_allow_html=True)

    if st.button("💾 Save Attendance", type="primary", width="stretch"):
        changes = [(bkey, stu, cidx, "" if pd.isna(sta) else str(sta))
                   for stu, sta in zip(edited["Student"], edited["Status"])]
        update_attendance(changes)
        iso = cdate.strftime("%Y-%m-%d")
        if S["dates"].get(batch, {}).get(str(cidx + 1)) != iso:
            S["dates"].setdefault(batch, {})[str(cidx + 1)] = iso
            save_settings(S)
        set_flash(f"✅ {class_label(batch, cidx)} saved")
        st.session_state["ver"] += 1
        st.rerun()

    with st.expander("📅 Edit all class dates"):
        dd = pd.DataFrame({
            "Class": [f"Class {j+1}" for j in range(n)],
            "Date": pd.to_datetime([class_date(batch, j) or None for j in range(n)], errors="coerce")})
        ded = st.data_editor(
            dd, hide_index=True, width="stretch", disabled=["Class"],
            column_config={"Date": st.column_config.DateColumn("Date", format="DD MMM YYYY")},
            key=f"dates_{bkey}_{n}_{st.session_state['ver']}")
        if st.button("💾 Save dates", width="stretch", key=f"save_dates_{bkey}"):
            S["dates"][batch] = {}
            for j, v in enumerate(ded["Date"].tolist()):
                if not pd.isna(v):
                    S["dates"][batch][str(j + 1)] = pd.to_datetime(v).strftime("%Y-%m-%d")
            save_settings(S)
            set_flash("✅ Class dates saved")
            st.session_state["ver"] += 1
            st.rerun()

    with st.expander("📊 Class-wise summary"):
        rows = []
        for j in range(n):
            pj = sum(att_b[k][j] == "P" for k in keys)
            aj = sum(att_b[k][j] == "A" for k in keys)
            rows.append({"Class": class_label(batch, j), "Present": pj, "Absent": aj,
                         "Not marked": len(keys) - pj - aj,
                         "Present %": round(pj / len(keys) * 100) if keys else 0})
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    with st.expander("📋 Full attendance sheet (all classes)"):
        stats, _ = student_stats(att_b, keys, n)
        full = pd.DataFrame({"Student": keys})
        for j in range(n):
            full[f"C{j+1}"] = [att_b[k][j] for k in keys]
        full["Present"], full["Absent"] = stats["Present"].values, stats["Absent"].values
        full["% of course"] = stats["Pct Total"].values
        st.dataframe(full, width="stretch", hide_index=True, height=420)
        st.download_button("⬇️ Download full sheet (CSV)", csv_bytes(full),
                           f"attendance_{bkey}.csv", "text/csv", width="stretch")

# ══════════════════════════════════════════════════════════════════════════════
# FOLLOW-UP (absentees + low attendance)
# ══════════════════════════════════════════════════════════════════════════════
def render_followup():
    if not batch_labels:
        st.info(NO_DATA); return
    batch = st.selectbox("📚 Batch", batch_labels, key="fu_batch")
    n = n_classes(batch)
    bkey = batch.replace(" ", "_")
    df_b = df_all[df_all["Batch"] == batch].reset_index(drop=True)
    keys = df_b["Key"].tolist()
    info = df_b.drop_duplicates("Key").set_index("Key")
    attendance = load_att()
    att_b = attendance.setdefault(bkey, {})
    ensure_students(att_b, keys)
    held = held_classes(att_b, keys, n)

    st.markdown('<div class="sec-header">📞 Absentees</div>', unsafe_allow_html=True)
    cidx = st.selectbox("Class", list(range(n)), index=held[-1] if held else 0,
                        format_func=lambda i: class_label(batch, i), key=f"fu_cls_{bkey}_{n}")
    absent = [k for k in keys if att_b[k][cidx] == "A"]
    if cidx not in held:
        st.info("Attendance has not been marked for this class yet.")
    elif not absent:
        st.success("🎉 Nobody was absent in this class.")
    else:
        st.caption(f"{len(absent)} absent in {class_label(batch, cidx)}")
        d = parse_iso(class_date(batch, cidx))
        when = d.strftime("%d %b") if d else "recent"
        html_rows = ""
        for k in absent:
            nm = info.loc[k, "Student Name"]
            ct = info.loc[k, "Contact"]
            msg = (f"Assalam o Alaikum {nm}, you were marked absent in the {batch} class "
                   f"on {when}. Please let us know if everything is okay. - Al Shaheed Academy")
            html_rows += (f'<div class="person"><div class="nm">{esc(k)}</div>'
                          f'<div class="sub">📱 {esc(ct) if str(ct).strip() else "no number"}</div>'
                          f'<div class="actions">{contact_links(ct, msg)}</div></div>')
        st.markdown(html_rows, unsafe_allow_html=True)

    st.markdown('<div class="sec-header">⚠️ Low Attendance</div>', unsafe_allow_html=True)
    if not held:
        st.info("No classes marked yet for this batch.")
        return
    thr = st.slider("Alert below (%)", 10, 100, int(S["low_att"]), 5, key="fu_thr")
    stats, _ = student_stats(att_b, keys, n)
    low = stats[stats["Pct Held"] < thr].sort_values("Pct Held")
    st.caption(f"Based on {len(held)} classes held so far · {len(low)} student(s) below {thr}%")
    if low.empty:
        st.success("✅ Everyone is above the limit.")
        return
    html_rows = ""
    for _, r in low.iterrows():
        k = r["Key"]
        pct = int(round(r["Pct Held"]))
        nm = info.loc[k, "Student Name"]
        ct = info.loc[k, "Contact"]
        msg = (f"Assalam o Alaikum {nm}, your attendance in the {batch} course is "
               f"{pct}%. Please attend classes regularly. - Al Shaheed Academy")
        html_rows += (f'<div class="person"><div class="nm">{esc(k)}'
                      f'<span class="badge">{pct}%</span></div>'
                      f'<div class="sub">Present {int(r["Present"])} of {len(held)} classes · '
                      f'📱 {esc(ct) if str(ct).strip() else "no number"}</div>'
                      f'<div class="actions">{contact_links(ct, msg)}</div></div>')
    st.markdown(html_rows, unsafe_allow_html=True)

# ══════════════════════════════════════════════════════════════════════════════
# CERTIFICATES
# ══════════════════════════════════════════════════════════════════════════════
def render_certs():
    if not batch_labels:
        st.info(NO_DATA); return
    batch = st.selectbox("📚 Batch", batch_labels, key="cert_batch")
    n = n_classes(batch)
    cfg = S["cert"]
    bkey = batch.replace(" ", "_")
    df_b = df_all[df_all["Batch"] == batch].reset_index(drop=True)
    keys = df_b["Key"].tolist()
    attendance = load_att()
    att_b = attendance.setdefault(bkey, {})
    ensure_students(att_b, keys)
    stats, held = student_stats(att_b, keys, n)
    stats["Certificate"] = [cert_category(p, pct, cfg)
                            for p, pct in zip(stats["Present"], stats["Pct Total"])]
    out = df_b[["Key", "Student Name", "Father Name", "Contact"]].drop_duplicates("Key").merge(stats, on="Key")

    counts = out["Certificate"].value_counts()
    st.markdown(cards_html([
        (int(counts.get("Completion", 0)), "🏅 Completion", "#2ca02c"),
        (int(counts.get("Participant", 0)), "📜 Participant", "#1f6feb"),
        (int(counts.get("Needs review", 0)), "🔎 Needs review", "#ff7f0e"),
        (int(counts.get("Not eligible", 0)), "⛔ Not eligible", "#d62728"),
    ]), unsafe_allow_html=True)
    st.caption(f"Completion: {cfg['completion']}%+ · Participant: up to {cfg['participant']}% · "
               f"Not eligible: {cfg['min_classes']} classes or fewer · "
               f"Percentages are out of {n} total classes (change in ⚙️ Settings).")
    if len(held) < n:
        st.warning(f"Only {len(held)} of {n} classes have been held so far, so this list is not final.")
    if counts.get("Needs review", 0):
        st.warning(f"{int(counts['Needs review'])} student(s) are between {cfg['participant']+1}% and "
                   f"{cfg['completion']-1}% and fit neither rule. Adjust the rules in ⚙️ Settings if needed.")

    choice = st.radio("Show", ["All", "Completion", "Participant", "Needs review", "Not eligible"],
                      horizontal=True, key="cert_filter")
    view = out if choice == "All" else out[out["Certificate"] == choice]
    view = view.sort_values(["Certificate", "Pct Total"], ascending=[True, False])
    table = view[["Student Name", "Father Name", "Present", "Absent", "Pct Total", "Certificate"]].rename(
        columns={"Pct Total": "Attendance %"})
    st.dataframe(table, width="stretch", hide_index=True, height=480,
                 column_config={"Attendance %": st.column_config.ProgressColumn(
                     "Attendance %", min_value=0, max_value=100, format="%.0f%%")})
    export = view[["Student Name", "Father Name", "Contact", "Present", "Absent", "Pct Total", "Certificate"]].copy()
    export.insert(0, "Batch", batch)
    export.insert(5, "Total Classes", n)
    export = export.rename(columns={"Pct Total": "Attendance %"})
    st.download_button(f"⬇️ Download list ({choice}) (CSV)", csv_bytes(export),
                       f"certificates_{bkey}_{choice.replace(' ', '_')}.csv", "text/csv",
                       width="stretch")

# ══════════════════════════════════════════════════════════════════════════════
# ADD STUDENT
# ══════════════════════════════════════════════════════════════════════════════
def render_add():
    show_flash()
    st.markdown('<div class="sec-header">➕ Register a new student</div>', unsafe_allow_html=True)
    if not _use_sheets():
        st.info("Adding students needs the Google Sheet connection (it is not set up in this session).")
        return
    fkey = f"add_student_{st.session_state.get('add_ver', 0)}"
    with st.form(fkey):
        batch = st.selectbox("Course / Batch", S["batches"])
        c1, c2 = st.columns(2)
        name    = c1.text_input("Student Name *")
        father  = c2.text_input("Father Name")
        gender  = c1.selectbox("Gender", ["Male", "Female"])
        age     = c2.text_input("Age Group", placeholder="e.g. 18-25")
        contact = c1.text_input("Contact Number *", placeholder="03XXXXXXXXX")
        parents = c2.text_input("Parents Contact Number")
        city    = c1.text_input("City", value="Karachi")
        area    = c2.text_input("Area")
        address = st.text_input("Residential address")
        qual    = c1.selectbox("Academic Qualification",
                               ["Matric", "Intermediate", "Bachelors", "Masters", "MPhil", "Diploma/DAE", "School"])
        inst    = c2.text_input("Institution")
        exp     = st.text_input("Professional Experience (job / internship)", placeholder="Leave empty if none")
        company = st.text_input("Company name (if any)")
        martyr  = st.radio("From a martyr's family?", ["No", "Yes"], horizontal=True)
        m_info  = st.text_input("If yes: Shaheed's name and date")
        laptop  = st.radio("Has a laptop / computer at home?", ["Yes", "No"], horizontal=True)
        it_done = st.text_input("IT courses done (if any)")
        go = st.form_submit_button("➕ Register Student", type="primary", width="stretch")

    if not go:
        return
    if not name.strip() or not contact.strip():
        st.error("Student Name and Contact Number are required.")
        return
    if not df_all.empty:
        ex = df_all[df_all["Batch"] == batch]
        dup = ex[(ex["Student Name"].str.strip().str.lower() == name.strip().lower()) &
                 (ex["Contact"].apply(clean_phone) == clean_phone(contact))]
        if not dup.empty:
            st.error("This student (same name and number) is already registered in this batch.")
            return
    try:
        import gspread
        sh = get_spreadsheet()
        try:
            ws = sh.worksheet(batch)
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title=batch, rows=500, cols=len(STANDARD_HEADERS))
        header = ws.row_values(1)
        if not header:
            ws.update(range_name="A1", values=[STANDARD_HEADERS])
            header = STANDARD_HEADERS
        all_vals = ws.get_all_values()
        sno_col = next((i for i, h in enumerate(header) if canon_name(h) == "S.No"), None)
        nums = []
        if sno_col is not None:
            for r in all_vals[1:]:
                if len(r) > sno_col and str(r[sno_col]).strip().isdigit():
                    nums.append(int(r[sno_col]))
        sno = (max(nums) if nums else max(len(all_vals) - 1, 0)) + 1
        values = {
            "Timestamp": now_pk().strftime("%d/%m/%Y %H:%M:%S"), "S.No": sno,
            "Student Name": name.strip(), "Father Name": father.strip(), "Gender": gender,
            "Age Group": age.strip(),
            "Martyr Family": ("Yes - " + m_info.strip()) if martyr == "Yes" else "No",
            "City": city.strip(), "Area": area.strip(), "Address": address.strip(),
            "Academic Qualification": qual, "Institution": inst.strip(),
            "Company": company.strip(), "Experience": exp.strip() or "Not applicable",
            "Contact": contact.strip(), "Parents Contact": parents.strip(),
            "Has Laptop": laptop, "IT Courses Done": it_done.strip(),
        }
        row = [str(values.get(canon_name(h) or "", "")) for h in header]
        ws.append_row(row, value_input_option="RAW")
    except Exception as e:
        st.error(f"Could not add the student: {e}")
        return
    load_batch_tab.clear()
    st.session_state["add_ver"] = st.session_state.get("add_ver", 0) + 1
    set_flash(f"✅ {name.strip()} registered in {batch}")
    st.rerun()

# ══════════════════════════════════════════════════════════════════════════════
# SETTINGS
# ══════════════════════════════════════════════════════════════════════════════
def render_settings():
    show_flash()
    st.markdown('<div class="sec-header">🔢 Number of classes per course</div>', unsafe_allow_html=True)
    new_classes = {}
    for b in S["batches"]:
        new_classes[b] = st.number_input(f"{b}", min_value=1, max_value=MAX_CLASSES,
                                         value=n_classes(b), step=1, key=f"set_cls_{b}")

    st.markdown('<div class="sec-header">🎓 Certificate rules</div>', unsafe_allow_html=True)
    cfg = S["cert"]
    cc1, cc2, cc3 = st.columns(3)
    comp = cc1.number_input("Completion: attendance % or more", 1, 100, int(cfg["completion"]), key="set_comp")
    part = cc2.number_input("Participant: attendance % or less", 0, 99, int(cfg["participant"]), key="set_part")
    minc = cc3.number_input("Not eligible: this many classes or fewer", 0, 20, int(cfg["min_classes"]), key="set_minc")
    st.caption("Tip: students between the Participant % and the Completion % show as 'Needs review'. "
               "Set Participant to one below Completion (for example 69) to remove that gap.")

    st.markdown('<div class="sec-header">⚠️ Low attendance alert</div>', unsafe_allow_html=True)
    low = st.slider("Default alert limit (%)", 10, 100, int(S["low_att"]), 5, key="set_low")

    if st.button("💾 Save settings", type="primary", width="stretch"):
        if part >= comp:
            st.error("Participant % must be lower than Completion %.")
        else:
            s = copy.deepcopy(S)
            s["classes"].update({b: int(v) for b, v in new_classes.items()})
            s["cert"] = {"completion": int(comp), "participant": int(part), "min_classes": int(minc)}
            s["low_att"] = int(low)
            save_settings(s)
            set_flash("✅ Settings saved")
            st.rerun()

    st.markdown('<div class="sec-header">📚 Courses (batches)</div>', unsafe_allow_html=True)
    st.write("Current: " + ", ".join(S["batches"]))
    nb = st.text_input("Add a new course", placeholder="e.g. Graphic Design", key="set_newb")
    if st.button("➕ Add course", width="stretch"):
        nb = nb.strip().replace("|", " ")
        if not nb:
            st.error("Type a course name first.")
        elif nb in S["batches"] or nb in (SHEET_TAB, SETTINGS_TAB) or nb.startswith("Backup"):
            st.error("That name is already used or reserved.")
        else:
            if _use_sheets():
                try:
                    import gspread
                    sh = get_spreadsheet()
                    try:
                        sh.worksheet(nb)
                    except gspread.WorksheetNotFound:
                        ws = sh.add_worksheet(title=nb, rows=500, cols=len(STANDARD_HEADERS))
                        ws.update(range_name="A1", values=[STANDARD_HEADERS])
                except Exception as e:
                    st.error(f"Could not create the tab: {e}")
                    return
            s = copy.deepcopy(S)
            s["batches"].append(nb)
            s["classes"][nb] = 10
            save_settings(s)
            set_flash(f"✅ '{nb}' added. A tab with the standard headings was created in your Google Sheet.")
            st.rerun()
    rm = st.selectbox("Remove a course from the app", ["—"] + S["batches"], key="set_rm")
    if st.button("🗑️ Remove course", width="stretch") and rm != "—":
        s = copy.deepcopy(S)
        s["batches"].remove(rm)
        save_settings(s)
        set_flash(f"'{rm}' removed from the app. Its data in Google Sheets was not deleted.")
        st.rerun()

    st.markdown('<div class="sec-header">🛟 Backup</div>', unsafe_allow_html=True)
    st.caption("A copy of the Attendance tab is made automatically once a day (last 7 are kept).")
    if st.button("Create backup now", width="stretch"):
        st.info(auto_backup(force=True))

# ─── RENDER ────────────────────────────────────────────────────────────────────
if role == "admin":
    t1, t2, t3, t4, t5, t6 = st.tabs(
        ["📊 Dashboard", "✅ Attendance", "📞 Follow-up", "🎓 Certificates", "➕ Add Student", "⚙️ Settings"])
    with t1: render_dashboard()
    with t2: render_attendance()
    with t3: render_followup()
    with t4: render_certs()
    with t5: render_add()
    with t6: render_settings()
else:
    render_attendance()
