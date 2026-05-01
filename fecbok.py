import sqlite3
import tempfile
import os
import streamlit as st
from pathlib import Path
from datetime import datetime
import subprocess

# yt-dlp imports
import yt_dlp

# ---------------------------- PAGE CONFIG ---------------------------- #
st.set_page_config(
    page_title="Social Media Guardian",
    page_icon="🛡️",
    layout="centered",  # أفضل للهواتف
    initial_sidebar_state="collapsed",
)

# ---------------------------- FFMPEG CHECK (للسحابة) ---------------------------- #
def check_ffmpeg():
    try:
        subprocess.run(["ffmpeg", "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except FileNotFoundError:
        return False

# ---------------------------- CUSTOM CSS (متجاوب للهواتف) ---------------------------- #
CUSTOM_CSS = """
<style>
    /* تحسين للهواتف */
    @media (max-width: 768px) {
        .stButton > button {
            width: 100%;
            font-size: 18px !important;
            padding: 12px !important;
        }
        .glass-card {
            padding: 16px !important;
        }
        .preview-card {
            flex-direction: column !important;
            text-align: center;
        }
        .thumbnail-img {
            max-width: 100% !important;
        }
        .stats-grid {
            grid-template-columns: 1fr !important;
            gap: 10px !important;
        }
    }

    /* Dark theme */
    :root {
        --bg-primary: #0a0f1e;
        --bg-secondary: #151c2c;
        --glass-bg: rgba(25, 33, 52, 0.6);
        --glass-border: rgba(66, 133, 244, 0.15);
        --accent: #4285F4;
        --text-primary: #e6edf3;
        --text-secondary: #8b949e;
        --card-radius: 20px;
    }
    .stApp {
        background: var(--bg-primary);
    }
    .stTextInput > div > div > input {
        background: var(--bg-secondary);
        color: var(--text-primary);
        border: 1px solid var(--glass-border);
        border-radius: 12px;
        padding: 14px 16px;
        font-size: 16px;
    }
    .stButton > button {
        background: linear-gradient(135deg, var(--accent), #1a73e8);
        color: white;
        border: none;
        border-radius: 14px;
        padding: 12px 24px;
        font-weight: 600;
        transition: 0.3s;
    }
    .stButton > button:hover {
        transform: scale(1.02);
        box-shadow: 0 0 15px rgba(66, 133, 244, 0.4);
    }
    .glass-card {
        background: var(--glass-bg);
        backdrop-filter: blur(16px);
        border: 1px solid var(--glass-border);
        border-radius: var(--card-radius);
        padding: 24px;
        margin-bottom: 20px;
    }
    .thumbnail-img {
        border-radius: 16px;
        width: 100%;
        max-width: 280px;
        margin: 0 auto;
        display: block;
    }
    .metadata {
        text-align: center;
    }
    .stats-grid {
        display: grid;
        grid-template-columns: repeat(3, 1fr);
        gap: 15px;
        margin-top: 20px;
    }
    .stat-item {
        background: var(--glass-bg);
        backdrop-filter: blur(12px);
        border: 1px solid var(--glass-border);
        border-radius: 16px;
        padding: 20px;
        text-align: center;
    }
    .stat-item h3 {
        font-size: 2rem;
        color: var(--accent);
        margin: 0;
    }
    .success-msg {
        color: #00c853;
        font-weight: bold;
        text-align: center;
        padding: 10px;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ---------------------------- DATABASE ---------------------------- #
DB_PATH = "guardian_history.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS downloads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT, title TEXT, uploader TEXT,
            duration REAL, upload_date TEXT,
            download_type TEXT, filesize INTEGER, timestamp TEXT
        )
    ''')
    conn.commit()
    conn.close()

def log_download(url, title, uploader, duration, upload_date, d_type, filesize):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        INSERT INTO downloads (url, title, uploader, duration, upload_date, download_type, filesize, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (url, title, uploader, duration, upload_date, d_type, filesize, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_stats():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT COUNT(*), COALESCE(SUM(filesize),0) FROM downloads')
    total_videos, total_bytes = c.fetchone()
    c.execute('SELECT uploader, COUNT(*) as cnt FROM downloads GROUP BY uploader ORDER BY cnt DESC LIMIT 1')
    top_source = c.fetchone()
    conn.close()
    total_storage = total_bytes / (1024*1024)
    most_source = top_source[0] if top_source else "N/A"
    return total_videos, round(total_storage, 2), most_source

init_db()

# ---------------------------- SIZE ESTIMATION ---------------------------- #
def format_size(bytes_val):
    if not bytes_val or bytes_val <= 0:
        return "غير معروف"
    if bytes_val < 1024:
        return f"{bytes_val} B"
    elif bytes_val < 1024*1024:
        return f"{bytes_val/1024:.1f} KB"
    else:
        return f"{bytes_val/(1024*1024):.1f} MB"

def estimate_size(info, quality):
    duration = info.get('duration')
    if not duration:
        return "غير معروف"
    formats = info.get('formats', [])
    if not formats:
        return "غير معروف"
    
    # بحث بسيط عن تنسيق مناسب
    target_height = 720 if quality == "HD" else 480
    for f in formats:
        if f.get('vcodec') != 'none' and f.get('height') and f['height'] >= target_height:
            size = f.get('filesize') or f.get('filesize_approx')
            if size:
                return format_size(size)
    return "غير معروف"

# ---------------------------- DOWNLOAD CORE ---------------------------- #
def find_downloaded_file(directory, ext=None):
    files = list(Path(directory).iterdir())
    files = [f for f in files if not f.name.endswith('.part') and f.is_file()]
    if ext:
        files = [f for f in files if f.suffix.lower() == ext.lower()]
    if not files:
        return None
    return str(max(files, key=lambda f: f.stat().st_mtime))

def fetch_video_info(url):
    ydl_opts = {'quiet': True, 'no_warnings': True, 'skip_download': True}
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        try:
            return ydl.extract_info(url, download=False)
        except Exception as e:
            raise Exception("فشل جلب معلومات الفيديو. تأكد من الرابط.")

def download_media(url, quality):
    temp_dir = tempfile.mkdtemp()
    outtmpl = os.path.join(temp_dir, '%(title)s.%(ext)s')
    ydl_opts = {'outtmpl': outtmpl, 'quiet': True, 'no_warnings': True}
    
    if quality == "HD":
        ydl_opts['format'] = 'bestvideo[height<=1080]+bestaudio/best[height<=1080]/best'
    elif quality == "SD":
        ydl_opts['format'] = 'bestvideo[height<=480]+bestaudio/best[height<=480]/best'
    else:  # AUDIO
        if not check_ffmpeg():
            raise Exception("FFmpeg غير موجود. لا يمكن استخراج الصوت.")
        ydl_opts['format'] = 'bestaudio/best'
        ydl_opts['postprocessors'] = [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }]
    
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])
    
    ext = 'mp3' if quality == "AUDIO" else None
    file_path = find_downloaded_file(temp_dir, ext)
    if not file_path:
        raise Exception("فشل التحميل، لم يتم العثور على الملف.")
    return file_path

# ---------------------------- UI LAYOUT (بسيط وسهل) ---------------------------- #
st.markdown("<h1 style='text-align: center; color: #4285F4;'>🛡️ الحارس الرقمي</h1>", unsafe_allow_html=True)
st.markdown("<p style='text-align: center; color: #8b949e;'>حمّل فيديوهات وحكايات فيسبوك بجودة عالية</p>", unsafe_allow_html=True)

# إدخال الرابط
url = st.text_input("رابط الفيديو", placeholder="https://www.facebook.com/...", label_visibility="collapsed")

# زر الجلب
if st.button("🔍 جلب المعلومات", use_container_width=True) and url:
    with st.spinner("جاري جلب بيانات الفيديو..."):
        try:
            info = fetch_video_info(url)
            st.session_state['info'] = info
            st.session_state['error'] = None
            st.rerun()
        except Exception as e:
            st.session_state['error'] = str(e)
            st.rerun()

# عرض الخطأ
if st.session_state.get('error'):
    st.error(st.session_state['error'])
    if st.button("حاول مرة أخرى"):
        st.session_state['error'] = None
        st.rerun()

# عرض معلومات الفيديو
info = st.session_state.get('info')
if info:
    title = info.get('title', 'بدون عنوان')
    uploader = info.get('uploader', 'مجهول')
    duration = info.get('duration', 0)
    mins, secs = divmod(int(duration), 60)
    dur_str = f"{mins}:{secs:02d}"
    thumb = info.get('thumbnail')
    
    # بطاقة المعاينة
    st.markdown('<div class="glass-card">', unsafe_allow_html=True)
    if thumb:
        st.image(thumb, use_column_width=True)
    st.markdown(f"### {title}")
    st.markdown(f"**الناشر:** {uploader}  |  **المدة:** {dur_str}")
    st.markdown('</div>', unsafe_allow_html=True)
    
    # خيارات التحميل
    st.markdown("### اختر جودة التحميل")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        size_hd = estimate_size(info, "HD")
        if st.button(f"📹 HD\n{size_hd}", use_container_width=True):
            with st.spinner("جاري تحميل HD..."):
                try:
                    path = download_media(url, "HD")
                    with open(path, 'rb') as f:
                        st.download_button("💾 حفظ الفيديو", f, file_name=os.path.basename(path), mime="video/mp4", key="hd_save")
                    log_download(url, title, uploader, duration, info.get('upload_date',''), 'HD', os.path.getsize(path))
                    st.success("تم التحميل بنجاح!")
                except Exception as e:
                    st.error(f"فشل التحميل: {e}")
    
    with col2:
        size_sd = estimate_size(info, "SD")
        if st.button(f"📹 SD\n{size_sd}", use_container_width=True):
            with st.spinner("جاري تحميل SD..."):
                try:
                    path = download_media(url, "SD")
                    with open(path, 'rb') as f:
                        st.download_button("💾 حفظ الفيديو", f, file_name=os.path.basename(path), mime="video/mp4", key="sd_save")
                    log_download(url, title, uploader, duration, info.get('upload_date',''), 'SD', os.path.getsize(path))
                    st.success("تم التحميل بنجاح!")
                except Exception as e:
                    st.error(f"فشل التحميل: {e}")
    
    with col3:
        if check_ffmpeg():
            size_audio = estimate_size(info, "AUDIO")
            if st.button(f"🎵 MP3\n{size_audio}", use_container_width=True):
                with st.spinner("جاري استخراج الصوت..."):
                    try:
                        path = download_media(url, "AUDIO")
                        with open(path, 'rb') as f:
                            st.download_button("💾 حفظ الصوت", f, file_name=os.path.basename(path), mime="audio/mpeg", key="audio_save")
                        log_download(url, title, uploader, duration, info.get('upload_date',''), 'AUDIO', os.path.getsize(path))
                        st.success("تم الاستخراج بنجاح!")
                    except Exception as e:
                        st.error(f"فشل الاستخراج: {e}")
        else:
            st.warning("⚠️ الصوت غير متاح حالياً (يتطلب FFmpeg)")

# إحصائيات
st.markdown("---")
st.markdown("<h3 style='text-align: center;'>📊 إحصائيات الحارس</h3>", unsafe_allow_html=True)
total, storage, top = get_stats()
st.markdown(f"""
<div class="stats-grid">
    <div class="stat-item"><h3>{total}</h3><p>تحميلات</p></div>
    <div class="stat-item"><h3>{storage} MB</h3><p>مساحة محفوظة</p></div>
    <div class="stat-item"><h3>{top}</h3><p>الأكثر تحميلاً</p></div>
</div>
""", unsafe_allow_html=True)