import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import datetime
import os, json, hmac
from io import BytesIO

# ─── PAGE CONFIG ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AL SHAHEED ACADEMY",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
  .metric-card {
    background: white; padding: 18px; border-radius: 12px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.09); text-align: center;
  }
  .metric-number { font-size: 2.4rem; font-weight: 800; }
  .metric-label  { font-size: 0.9rem; color: #666; margin-top: 4px; }
  .sec-header {
    font-size: 1.2rem; font-weight: 700; color: #222;
    border-left: 5px solid #1f77b4; padding-left: 10px;
    margin: 16px 0 8px;
  }
</style>
""", unsafe_allow_html=True)

# ─── PASSWORD LOGIN ────────────────────────────────────────────────────────────
# Password is read from Streamlit "Secrets" (key: app_password).
# If no password is set (e.g. running locally), the login screen is skipped.
def check_password():
    try:
        real_pw = st.secrets["app_password"]
    except Exception:
        return True
    if st.session_state.get("auth_ok"):
        return True
    st.title("🔒 Al Shaheed Academy")
    st.caption("Please enter the password to continue")
    entered = st.text_input("Password", type="password")
    if st.button("Login", type="primary"):
        if hmac.compare_digest(entered, str(real_pw)):
            st.session_state["auth_ok"] = True
            st.rerun()
        else:
            st.error("❌ Wrong password")
    return False

if not check_password():
    st.stop()

# ─── ATTENDANCE STORAGE (Google Sheets online, JSON file locally) ──────────────
ATT_FILE  = "attendance_data.json"   # used only when running locally
SHEET_TAB = "Attendance"             # tab name inside your Google Sheet
TOTAL_CLS = 10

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
def get_worksheet():
    import gspread
    sh = get_spreadsheet()
    try:
        ws = sh.worksheet(SHEET_TAB)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=SHEET_TAB, rows=1000, cols=TOTAL_CLS + 2)
    return ws

def _read_sheet():
    rows = get_worksheet().get_all_values()
    data = {}
    for r in rows[1:]:
        if len(r) < 2 or not r[0] or not r[1]:
            continue
        vals = (r[2:] + [""] * TOTAL_CLS)[:TOTAL_CLS]
        data.setdefault(r[0], {})[r[1]] = vals
    return data

def _write_sheet(data):
    header = ["Batch", "Student Name"] + [f"Class {i}" for i in range(1, TOTAL_CLS + 1)]
    rows = [header]
    for batch, studs in data.items():
        for name, vals in studs.items():
            rows.append([batch, name] + (list(vals) + [""] * TOTAL_CLS)[:TOTAL_CLS])
    ws = get_worksheet()
    ws.clear()
    ws.update(range_name="A1", values=rows)

def _read_json():
    if os.path.exists(ATT_FILE):
        with open(ATT_FILE) as f:
            return json.load(f)
    return {}

def _write_json(data):
    with open(ATT_FILE, "w") as f:
        json.dump(data, f, indent=2)

def load_att():
    # Read once per session (saves Google API calls); refreshed after each save
    if "att_cache" not in st.session_state:
        try:
            st.session_state["att_cache"] = _read_sheet() if _use_sheets() else _read_json()
        except Exception as e:
            st.error(f"Could not load attendance from Google Sheets: {e}")
            st.stop()
    return st.session_state["att_cache"]

def save_att(data):
    try:
        if _use_sheets():
            _write_sheet(data)
        else:
            _write_json(data)
        st.session_state["att_cache"] = data
    except Exception as e:
        st.error(f"Could not save attendance: {e}")
        st.stop()

# ─── NORMALIZATION ─────────────────────────────────────────────────────────────
def norm_academic(v):
    v = str(v).strip().lower()
    if v in ("nan","none",""):               return "Unknown"
    if "mphil" in v or "m.phil" in v:        return "MPhil"
    if "master" in v:                         return "Masters"
    if any(x in v for x in ("bachelor","b.sc","bba","graduation","undergraduate","under graduate")): return "Bachelors"
    if any(x in v for x in ("intermediate","inter","fa","fsc","f.sc")): return "Intermediate"
    if "matric" in v or "metric" in v:        return "Matric"
    if "diploma" in v or "dae" in v:          return "Diploma/DAE"
    if "school" in v:                         return "School"
    return str(v).strip().title()

def is_martyr(v):
    v = str(v).strip().lower()
    return "No" if v in ("no","nan","none","n/a","") else "Yes"

def norm_city(v):
    v = str(v).strip().lower()
    if "karachi" in v or "karchi" in v: return "Karachi"
    return str(v).strip().title()

def norm_exp(v):
    v = str(v).strip().lower()
    if v in ("nan","none","","not applicable","no"): return "No Experience"
    return str(v).strip().title()

@st.cache_data
def load_excel(file_bytes):
    return pd.read_excel(BytesIO(file_bytes))

def preprocess(df, batch_name):
    df = df.copy()
    df["Batch"] = batch_name
    rename = {}
    for c in df.columns:
        cl = c.lower().replace("\n", " ").strip()
        if cl in ("s.no","s no","sno"):                            rename[c] = "S.No"
        elif "student name" in cl:                                 rename[c] = "Student Name"
        elif "father name" in cl:                                  rename[c] = "Father Name"
        elif "gender" in cl:                                       rename[c] = "Gender"
        elif "age group" in cl:                                    rename[c] = "Age Group"
        elif "martyr" in cl:                                       rename[c] = "Martyr Family"
        elif "city name" in cl:                                    rename[c] = "City"
        elif "area name" in cl:                                    rename[c] = "Area"
        elif "residential address" in cl:                          rename[c] = "Address"
        elif "academic qualification" in cl:                       rename[c] = "Academic Qualification"
        elif "name of institution" in cl:                          rename[c] = "Institution"
        elif "matriculation grade" in cl:                          rename[c] = "Matric Grade"
        elif "intermediate grade" in cl:                           rename[c] = "Inter Grade"
        elif "bachelor grade" in cl:                               rename[c] = "Bachelor Grade"
        elif "masters grade" in cl:                                rename[c] = "Masters Grade"
        elif "mphil grade" in cl:                                  rename[c] = "MPhil Grade"
        elif "company name" in cl:                                 rename[c] = "Company"
        elif "professional experience" in cl:                      rename[c] = "Experience"
        elif "help you in your career" in cl:                      rename[c] = "Career Goals"
        elif "relevant to your job" in cl:                         rename[c] = "Job Relevance"
        elif "parents contact" in cl:                              rename[c] = "Parents Contact"
        elif "contact" in cl and "parent" not in cl:               rename[c] = "Contact"
        elif "laptop" in cl or "computer system" in cl:            rename[c] = "Has Laptop"
        elif "it courses" in cl:                                   rename[c] = "IT Courses Done"
        elif "timestamp" in cl:                                    rename[c] = "Timestamp"
    df = df.rename(columns=rename)
    if "Academic Qualification" in df.columns:
        df["Academic Qualification"] = df["Academic Qualification"].apply(norm_academic)
    if "Martyr Family" in df.columns:
        df["Martyr Family"] = df["Martyr Family"].apply(is_martyr)
    if "Gender" in df.columns:
        df["Gender"] = df["Gender"].str.strip().str.title()
    if "City" in df.columns:
        df["City"] = df["City"].apply(norm_city)
    if "Experience" in df.columns:
        df["Experience"] = df["Experience"].apply(norm_exp)
    if "S.No" not in df.columns:
        df.insert(0, "S.No", range(1, len(df)+1))
    return df

# ─── SIDEBAR ───────────────────────────────────────────────────────────────────
st.sidebar.image("https://img.icons8.com/fluency/96/graduation-cap.png", width=70)
st.sidebar.title("🎓 UPLOAD EXCEL FILE")
st.sidebar.markdown("---")
st.sidebar.subheader("📂 Batch Files Upload")
pbi_up = st.sidebar.file_uploader("Power BI Batch",  type=["xlsx","xls"], key="pbi")
ger_up = st.sidebar.file_uploader("German Batch",    type=["xlsx","xls"], key="ger")
vid_up = st.sidebar.file_uploader("Video Editing Batch", type=["xlsx","xls"], key="vid")
dan_up = st.sidebar.file_uploader("Data Analysis Batch", type=["xlsx","xls"], key="dan")
st.sidebar.markdown("---")
st.sidebar.caption("Upload your excel file here")

@st.cache_data(ttl=300, show_spinner=False)
def load_batch_tab(tab_name):
    """Read a batch's student data from its tab in the Google Sheet."""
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
    df = df.loc[:, [c != "" for c in df.columns]]      # drop columns with no heading
    df = df[(df != "").any(axis=1)]                     # drop fully empty rows
    return df.reset_index(drop=True)

if _use_sheets():
    if st.sidebar.button("🔄 Refresh data from Google Sheet"):
        load_batch_tab.clear()
        st.rerun()

# Tab names in the Google Sheet must match these batch names exactly
uploads = {"Power BI": pbi_up, "German": ger_up, "Video Editing": vid_up,
           "Data Analysis": dan_up}

dfs, batch_labels = [], []
for label, up in uploads.items():
    raw = None
    if up:                                   # an uploaded file wins (backup option)
        raw = load_excel(up.read())
    elif _use_sheets():                      # otherwise read the Google Sheet tab
        try:
            raw = load_batch_tab(label)
        except Exception as e:
            st.sidebar.error(f"Could not read '{label}' tab: {e}")
    if raw is not None and len(raw) > 0:
        dfs.append(preprocess(raw, label))
        batch_labels.append(label)

if not dfs:
    st.warning("No student data found. Add batch tabs (Power BI, German, Video Editing, Data Analysis) "
               "to your Google Sheet, or upload a file from the sidebar.")
    st.stop()

df_all = pd.concat(dfs, ignore_index=True)

# ─── MAIN ──────────────────────────────────────────────────────────────────────
st.title("🎓 Al Shaheed Academy - Dashboard")
st.caption(f"Updated: {datetime.now().strftime('%d %B %Y  %I:%M %p')}")
st.markdown("---")

tab1, tab2 = st.tabs(["📊  Dashboard & Analytics", "📋  Attendance Sheet"])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 1
# ══════════════════════════════════════════════════════════════════════════════
with tab1:

    st.markdown('<div class="sec-header">🔍 Filters</div>', unsafe_allow_html=True)
    fc1,fc2,fc3,fc4 = st.columns(4)

    batch_f  = fc1.multiselect("Batch",          batch_labels, default=batch_labels)
    g_opts   = sorted(df_all["Gender"].dropna().unique().tolist()) if "Gender" in df_all.columns else []
    gender_f = fc2.multiselect("Gender",          g_opts, default=g_opts)
    q_opts   = sorted(df_all["Academic Qualification"].dropna().unique().tolist()) if "Academic Qualification" in df_all.columns else []
    qual_f   = fc3.multiselect("Qualification",   q_opts, default=q_opts)
    martyr_f = fc4.multiselect("Martyr Family",   ["Yes","No"], default=["Yes","No"])

    df_f = df_all.copy()
    if batch_f:
        df_f = df_f[df_f["Batch"].isin(batch_f)]
    if gender_f and "Gender" in df_f.columns:
        df_f = df_f[df_f["Gender"].isin(gender_f)]
    if qual_f and "Academic Qualification" in df_f.columns:
        df_f = df_f[df_f["Academic Qualification"].isin(qual_f)]
    if martyr_f and "Martyr Family" in df_f.columns:
        df_f = df_f[df_f["Martyr Family"].isin(martyr_f)]

    st.markdown("---")

    # METRIC CARDS
    st.markdown('<div class="sec-header">📈 Overview</div>', unsafe_allow_html=True)
    m1,m2,m3,m4 = st.columns(4)
    total   = len(df_f)
    male    = int((df_f["Gender"]=="Male").sum())   if "Gender"        in df_f.columns else 0
    female  = int((df_f["Gender"]=="Female").sum()) if "Gender"        in df_f.columns else 0
    martyrs = int((df_f["Martyr Family"]=="Yes").sum()) if "Martyr Family" in df_f.columns else 0

    for col,val,lbl,clr in [
        (m1,total,  "Total Students",  "#1f77b4"),
        (m2,male,   "👨 Male",          "#2ca02c"),
        (m3,female, "👩 Female",        "#e377c2"),
        (m4,martyrs,"🌟 Martyr Family", "#ff7f0e"),
    ]:
        col.markdown(f"""
        <div class="metric-card">
          <div class="metric-number" style="color:{clr};">{val}</div>
          <div class="metric-label">{lbl}</div>
        </div>""", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # CHARTS
    ch1,ch2 = st.columns(2)
    with ch1:
        st.markdown("**👥 Gender Distribution**")
        if "Gender" in df_f.columns:
            gd = df_f["Gender"].value_counts().reset_index()
            gd.columns = ["Gender","Count"]
            fig = px.pie(gd, names="Gender", values="Count", hole=0.45,
                         color_discrete_map={"Male":"#1f77b4","Female":"#e377c2"})
            fig.update_layout(height=290, margin=dict(t=10,b=10,l=10,r=10))
            st.plotly_chart(fig, use_container_width=True)

    with ch2:
        st.markdown("**🎓 Academic Qualification**")
        if "Academic Qualification" in df_f.columns:
            qd = df_f["Academic Qualification"].value_counts().reset_index()
            qd.columns = ["Qualification","Count"]
            fig2 = px.bar(qd, x="Count", y="Qualification", orientation="h",
                          color="Qualification",
                          color_discrete_sequence=px.colors.qualitative.Bold, text="Count")
            fig2.update_layout(height=290, margin=dict(t=10,b=10,l=10,r=10),
                               showlegend=False, yaxis_title="", xaxis_title="")
            fig2.update_traces(textposition="outside")
            st.plotly_chart(fig2, use_container_width=True)

    ch3,ch4 = st.columns(2)
    with ch3:
        st.markdown("**💼 Professional Experience**")
        if "Experience" in df_f.columns:
            ed = df_f["Experience"].value_counts().reset_index()
            ed.columns = ["Experience","Count"]
            fig3 = px.bar(ed, x="Experience", y="Count", color="Experience",
                          color_discrete_sequence=px.colors.qualitative.Pastel, text="Count")
            fig3.update_layout(height=290, margin=dict(t=10,b=10,l=10,r=10),
                               showlegend=False, xaxis_title="", yaxis_title="")
            fig3.update_traces(textposition="outside")
            st.plotly_chart(fig3, use_container_width=True)

    with ch4:
        st.markdown("**🌟 Martyr Family by Gender**")
        if "Martyr Family" in df_f.columns and "Gender" in df_f.columns:
            md = df_f.groupby(["Gender","Martyr Family"]).size().reset_index(name="Count")
            fig4 = px.bar(md, x="Gender", y="Count", color="Martyr Family", barmode="group",
                          color_discrete_map={"Yes":"#ff7f0e","No":"#aec7e8"}, text="Count")
            fig4.update_layout(height=290, margin=dict(t=10,b=10,l=10,r=10),
                               xaxis_title="", yaxis_title="")
            fig4.update_traces(textposition="outside")
            st.plotly_chart(fig4, use_container_width=True)

    if "City" in df_f.columns:
        st.markdown('<div class="sec-header">🏙️ City-wise Students</div>', unsafe_allow_html=True)
        cd = df_f["City"].value_counts().reset_index()
        cd.columns = ["City","Students"]
        st.dataframe(cd, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown('<div class="sec-header">📋 Student List</div>', unsafe_allow_html=True)
    srch = st.text_input("🔎 Student Name Search", placeholder="Naam likhein...")

    disp = [c for c in ["S.No","Batch","Student Name","Father Name","Gender",
                         "Academic Qualification","City","Area","Contact",
                         "Parents Contact","Martyr Family","Experience","Institution"]
            if c in df_f.columns]
    df_show = df_f[disp].copy()
    if srch:
        df_show = df_show[df_show["Student Name"].str.contains(srch, case=False, na=False)]

    st.dataframe(df_show, use_container_width=True, hide_index=True, height=420)
    st.caption(f"Showing {len(df_show)} of {len(df_f)} students")
    st.download_button("⬇️ Filtered Data (CSV)", df_f.to_csv(index=False).encode(),
                       "filtered_students.csv","text/csv")


# ══════════════════════════════════════════════════════════════════════════════
# TAB 2 — ATTENDANCE
# ══════════════════════════════════════════════════════════════════════════════
with tab2:

    st.markdown('<div class="sec-header">📋 Attendance Sheet</div>', unsafe_allow_html=True)

    top1, top2 = st.columns([2,3])
    sel_batch  = top1.selectbox("Select Batch", batch_labels)
    cls_labels = [f"Class {i}" for i in range(1, TOTAL_CLS+1)]

    # Column hide/show
    with top2:
        st.markdown("**Extra Columns (Show/Hide):**")
        optional_cols = ["Academic Qualification","City","Area",
                         "Martyr Family","Experience","Institution","Parents Contact"]
        visible_opt = st.multiselect(
            "Columns", options=optional_cols,
            default=["Academic Qualification","City","Martyr Family"],
            label_visibility="collapsed"
        )

    st.markdown("---")

    df_b = df_all[df_all["Batch"]==sel_batch].copy().reset_index(drop=True)
    if "Student Name" not in df_b.columns:
        st.error("Student Name column not found")
        st.stop()

    students = df_b["Student Name"].fillna("Unknown").tolist()

    # Load / init attendance
    attendance = load_att()
    bkey = sel_batch.replace(" ","_")
    if bkey not in attendance:
        attendance[bkey] = {}
    for s in students:
        if s not in attendance[bkey]:
            attendance[bkey][s] = [""] * TOTAL_CLS

    # Search
    srch_att = st.text_input("🔎 Student Search", placeholder="Put Name...")

    # Quick mark row
    qm1,qm2,qm3,qm4,_ = st.columns([2,2,2,2,4])
    sel_cls  = qm1.selectbox("Class", cls_labels, key="qcls", label_visibility="collapsed")
    cidx     = int(sel_cls.split(" ")[1]) - 1
    if qm2.button("✅ All Present"):
        for s in students: attendance[bkey][s][cidx] = "P"
        save_att(attendance); st.rerun()
    if qm3.button("❌ All Absent"):
        for s in students: attendance[bkey][s][cidx] = "A"
        save_att(attendance); st.rerun()
    if qm4.button("🗑️ Clear"):
        for s in students: attendance[bkey][s][cidx] = ""
        save_att(attendance); st.rerun()

    st.markdown("---")

    # Build editable dataframe
    fixed_cols = ["S.No","Student Name","Father Name","Gender","Contact"]
    info_cols  = [c for c in fixed_cols + visible_opt if c in df_b.columns]

    rows = []
    for _, row in df_b.iterrows():
        s = str(row.get("Student Name","Unknown"))
        av = attendance[bkey].get(s, [""]*TOTAL_CLS)
        d  = {c: row.get(c,"") for c in info_cols}
        for j,cl in enumerate(cls_labels):
            d[cl] = av[j] if j < len(av) else ""
        # summary
        p = av.count("P"); a = av.count("A")
        d["📊 Summary"] = f"{p}P / {a}A / {TOTAL_CLS-p-a}?"
        rows.append(d)

    df_att = pd.DataFrame(rows)
    if srch_att:
        df_att = df_att[df_att["Student Name"].str.contains(srch_att, case=False, na=False)]

    st.markdown(f"**{sel_batch} Batch — {len(df_att)} students — Total Classes: {TOTAL_CLS}**")

    # Remove summary col before editing
    df_att_edit = df_att.drop(columns=["📊 Summary"])

    edited = st.data_editor(
        df_att_edit,
        use_container_width=True,
        hide_index=True,
        height=520,
        column_config={
            **{cl: st.column_config.SelectboxColumn(
                cl, options=["P","A",""], width="small"
            ) for cl in cls_labels},
            "S.No": st.column_config.NumberColumn("S.No", width="small"),
        },
        disabled=info_cols,
        key="att_ed"
    )

    # ── LIVE COUNTIF — har class ka alag Present / Absent count ───────────────
    st.markdown("**📊 Class-wise Live Count:**")
    count_cols = st.columns(TOTAL_CLS)
    for j, cl in enumerate(cls_labels):
        col_vals = edited[cl].fillna("").astype(str).str.strip().tolist()
        p = col_vals.count("P")
        a = col_vals.count("A")
        count_cols[j].markdown(
            f"<div style='background:#0E1117; border-radius:8px; padding:8px 4px;"
            f"text-align:center; border:1px solid #dde; font-size:0.82rem;'>"
            f"<b>{cl}</b><br>"
            f"<span style='color:#2ca02c; font-weight:700;'>✅ {p}</span><br>"
            f"<span style='color:#d62728; font-weight:700;'>❌ {a}</span>"
            f"</div>",
            unsafe_allow_html=True
        )

    if st.button("💾 Save Attendance", type="primary"):
        for _, erow in edited.iterrows():
            s = str(erow.get("Student Name",""))
            if s in attendance[bkey]:
                for j,cl in enumerate(cls_labels):
                    val = erow.get(cl,"")
                    attendance[bkey][s][j] = "" if pd.isna(val) else str(val)
        save_att(attendance)
        st.success("✅ Attendance has been saved")
        st.rerun()

    # ── CLASS-WISE SUMMARY ─────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown('<div class="sec-header">📊 Class-wise Attendance Summary</div>', unsafe_allow_html=True)
    sm_cols = st.columns(TOTAL_CLS)
    for j,cl in enumerate(cls_labels):
        p = sum(1 for s in students
                if j < len(attendance[bkey].get(s,[])) and attendance[bkey][s][j]=="P")
        pct = round(p/len(students)*100) if students else 0
        sm_cols[j].metric(cl, f"{p}/{len(students)}", f"{pct}%")

    # ── STUDENT-WISE SUMMARY ───────────────────────────────────────────────────
    st.markdown("**Per-Student Attendance**")
    sum_rows = []
    for s in students:
        av  = attendance[bkey].get(s, [""]*TOTAL_CLS)
        p   = av.count("P"); a = av.count("A")
        pct = round(p/TOTAL_CLS*100, 1)
        sum_rows.append({"Student Name":s,"Present":p,"Absent":a,
                         "Not Marked":TOTAL_CLS-p-a,"Attendance %":pct})
    df_sum = pd.DataFrame(sum_rows).sort_values("Attendance %", ascending=False)
    st.dataframe(df_sum, use_container_width=True, hide_index=True, height=320)

    # ── DOWNLOAD ───────────────────────────────────────────────────────────────
    st.markdown("---")
    dl1, dl2 = st.columns(2)

    # Full attendance sheet (all info cols + class cols)
    full_rows = []
    for _, row in df_b.iterrows():
        s  = str(row.get("Student Name","Unknown"))
        av = attendance[bkey].get(s,[""]*TOTAL_CLS)
        d  = {c: row.get(c,"") for c in info_cols}
        for j,cl in enumerate(cls_labels):
            d[cl] = av[j] if j < len(av) else ""
        p = av.count("P"); a = av.count("A")
        d["Total Present"] = p
        d["Total Absent"]  = a
        d["Attendance %"]  = f"{round(p/TOTAL_CLS*100,1)}%"
        full_rows.append(d)

    df_dl = pd.DataFrame(full_rows)
    # Add live P/A count to download too
    df_dl["Present Count"] = df_dl.apply(
        lambda r: sum(1 for cl in cls_labels if str(r.get(cl,"")).strip()=="P"), axis=1)
    df_dl["Absent Count"]  = df_dl.apply(
        lambda r: sum(1 for cl in cls_labels if str(r.get(cl,"")).strip()=="A"), axis=1)
    dl1.download_button(
        "⬇️ Attendance Sheet Download (CSV)",
        data=df_dl.to_csv(index=False).encode("utf-8"),
        file_name=f"attendance_{sel_batch.replace(' ','_')}.csv",
        mime="text/csv"
    )
    dl2.download_button(
        "⬇️ Summary Download (CSV)",
        data=df_sum.to_csv(index=False).encode("utf-8"),
        file_name=f"summary_{sel_batch.replace(' ','_')}.csv",
        mime="text/csv"
    )
