import os
import subprocess
import tempfile

import imageio_ffmpeg
import numpy as np
import streamlit as st
from deep_translator import GoogleTranslator
from faster_whisper import WhisperModel

# Bundled FFmpeg binary (works without packages.txt)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

st.set_page_config(page_title="SubtitleAI", page_icon="🎬", layout="wide")

st.markdown("""
<style>
#MainMenu, header, footer {visibility: hidden;}
.block-container {padding-top: 0 !important; max-width: 100% !important;}
.nav {background:#fff; padding:14px 40px; font-weight:700; font-size:20px; color:#1d4ed8;
      border-bottom:1px solid #e2e8f0; margin:0 -5rem;}
.hero {background:linear-gradient(135deg,#1d4ed8,#2563eb); color:#fff; padding:48px 60px;
       margin:0 -5rem 32px -5rem; display:flex; gap:40px; align-items:center;
       justify-content:center; flex-wrap:wrap;}
.hero h1 {color:#fff; font-size:44px; line-height:1.1; margin:0 0 12px 0; max-width:480px;}
.hero p {color:#dbeafe; font-size:17px; max-width:480px; margin:0;}
.sample {background:rgba(255,255,255,.15); border:1px solid rgba(255,255,255,.3);
         border-radius:14px; padding:70px 28px; width:360px; text-align:center; font-weight:600;}
div[data-testid="stVerticalBlockBorderWrapper"] {background:#fff; border-radius:14px;
        border:1px solid #e2e8f0; box-shadow:0 2px 8px rgba(15,23,42,.06);}
.card-title {font-weight:700; font-size:17px; color:#0f172a; margin-bottom:6px;}
.placeholder {border:2px dashed #cbd5e1; border-radius:12px; padding:48px 16px;
              text-align:center; color:#64748b;}
.stButton > button, .stDownloadButton > button {background:#2563eb; color:#fff; border:0;
        border-radius:8px; font-weight:600; width:100%; padding:10px;}
.stButton > button:hover, .stDownloadButton > button:hover {background:#1d4ed8; color:#fff;}
</style>
<div class="nav">🎬 SubtitleAI</div>
<div class="hero"><div><h1>AI-Powered Subtitle Generation</h1>
<p>Automatically generate, translate, and sync subtitles with professional accuracy.</p></div>
<div class="sample">Your subtitles will appear here with perfect timing</div></div>
""", unsafe_allow_html=True)

LANGS = {"Same as spoken": None, "🇬🇧 English": "en", "🇵🇰 Urdu": "ur", "🇮🇳 Hindi": "hi",
         "🇸🇦 Arabic": "ar", "🇫🇷 French": "fr", "🇪🇸 Spanish": "es", "🇩🇪 German": "de"}
VIDEO_EXT = (".mp4", ".avi", ".mov")


@st.cache_resource
def load_model():
    return WhisperModel("tiny", device="cpu", compute_type="int8")


def load_audio(path):
    cmd = [FFMPEG, "-nostdin", "-i", path, "-f", "s16le", "-ac", "1", "-ar", "16000", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.int16).astype(np.float32) / 32768.0


def fmt(t):
    h, m, s = int(t // 3600), int(t % 3600 // 60), int(t % 60)
    return f"{h:02d}:{m:02d}:{s:02d},{int((t - int(t)) * 1000):03d}"


def make_srt(segments, target):
    out = []
    for i, seg in enumerate(segments, 1):
        text = seg.text.strip()
        if target:
            try:
                text = GoogleTranslator(source="auto", target=target).translate(text)
            except Exception:
                pass
        out.append(f"{i}\n{fmt(seg.start)} --> {fmt(seg.end)}\n{text}\n")
    return "\n".join(out)


_, mid, _ = st.columns([1, 2.4, 1])
with mid:
    with st.container(border=True):
        st.markdown('<div class="card-title">🎥 Video Preview</div>', unsafe_allow_html=True)
        prev = st.empty()
        prev.markdown('<div class="placeholder">Upload your video or audio file to begin<br>'
                      '<small>Supported formats: MP4, AVI, MOV, MP3, WAV, OGG, M4A</small></div>',
                      unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown('<div class="card-title">⬆️ Upload Media</div>', unsafe_allow_html=True)
        uploaded = st.file_uploader("Drag & drop your files here", type=[e[1:] for e in VIDEO_EXT] +
                                    ["mp3", "wav", "ogg", "m4a"])
        choice = st.selectbox("Target Language", list(LANGS))
        go = st.button("✨ Generate Subtitles")

    if uploaded:
        ext = os.path.splitext(uploaded.name)[1].lower()
        with prev.container():
            st.video(uploaded) if ext in VIDEO_EXT else st.audio(uploaded)

    if uploaded and go:
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "input" + ext)
            with open(src, "wb") as f:
                f.write(uploaded.getbuffer())
            try:
                with st.spinner("Transcribing with Whisper..."):
                    segs, info = load_model().transcribe(load_audio(src))
                    segs = list(segs)
                with st.spinner("Creating subtitles..."):
                    srt = make_srt(segs, LANGS[choice])
            except Exception as e:
                st.error(f"Could not process this file: {e}")
                st.stop()
            with open(os.path.join(tmp, "subs.srt"), "w", encoding="utf-8") as f:
                f.write(srt)
            video_bytes = None
            if ext in VIDEO_EXT:
                with st.spinner("Embedding subtitles with FFmpeg..."):
                    r = subprocess.run([FFMPEG, "-y", "-i", "input" + ext, "-vf",
                                        "subtitles=subs.srt", "-c:a", "copy", "output.mp4"],
                                       cwd=tmp, capture_output=True)
                    outp = os.path.join(tmp, "output.mp4")
                    if r.returncode == 0 and os.path.exists(outp):
                        video_bytes = open(outp, "rb").read()
            st.session_state["result"] = {"srt": srt, "video": video_bytes, "lang": info.language}

    res = st.session_state.get("result")
    if res:
        with st.container(border=True):
            st.markdown('<div class="card-title">✅ Your Subtitles</div>', unsafe_allow_html=True)
            st.caption(f"Detected spoken language: {res['lang']}")
            st.text_area("Preview", res["srt"], height=220)
            st.download_button("⬇️ Download .srt", res["srt"], "subtitles.srt")
            if res["video"]:
                st.video(res["video"])
                st.download_button("⬇️ Download video with subtitles", res["video"],
                                   "subtitled.mp4", mime="video/mp4")
            elif uploaded and ext in VIDEO_EXT:
                st.info("Subtitle embedding was not possible on this server. Use the .srt file.")
