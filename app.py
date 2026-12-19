import base64
import json
import os
import subprocess
import tempfile

import imageio_ffmpeg
import numpy as np
import streamlit as st
import streamlit.components.v1 as components
from deep_translator import GoogleTranslator
from faster_whisper import WhisperModel

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()  # bundled FFmpeg, no packages.txt needed
st.set_page_config(page_title="Video Subtitle Generator", page_icon="🎬", layout="wide")

st.markdown("""
<style>
#MainMenu, header, footer {visibility: hidden;}
.block-container {padding-top: 0 !important; padding-bottom: 0 !important; max-width: 100% !important;}
.nav {background:#4e73df; color:#fff; padding:16px 40px; font-weight:600; font-size:20px;
      margin:0 -5rem 32px -5rem; box-shadow:0 .15rem 1.75rem rgba(58,59,69,.15);}
.title {text-align:center; margin-bottom:28px;}
.title h1 {font-size:40px; font-weight:700; margin:0 0 8px 0; color:#212529;}
.title p {font-size:20px; color:#6c757d; margin:0;}
div[data-testid="stVerticalBlockBorderWrapper"] {background:#fff; border:1px solid #e3e6f0;
        border-radius:6px; box-shadow:0 .15rem 1.75rem rgba(58,59,69,.15);}
.ctitle {font-size:26px; font-weight:500; margin:6px 0 14px 0; color:#212529;}
.status {font-size:15px; font-weight:400; margin-left:14px; color:#5a5c69;}
.dot {display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:5px;}
.ph {text-align:center; padding:40px 0; color:#6c757d; font-size:17px;}
.ph .ico {font-size:72px;}
.stButton > button {background:#4e73df; color:#fff; border:0; border-radius:6px; font-weight:700;
        width:100%; padding:14px;}
.stButton > button:hover {background:#3a5ccc; color:#fff;}
.stDownloadButton > button {width:100%; padding:14px; font-size:18px; border-radius:6px; font-weight:500;}
.foot {background:#212529; color:#fff; text-align:center; padding:24px; margin:40px -5rem 0 -5rem;}
</style>
<div class="nav">🎬 Subtitle Generator</div>
<div class="title"><h1>Video/Audio Subtitle Generator</h1>
<p>Supports English, German, and other languages</p></div>
""", unsafe_allow_html=True)

LANGS = {"English": "en", "Urdu (اردو)": "ur", "French": "fr", "German": "de",
         "Spanish": "es", "Portuguese": "pt"}
VIDEO_EXT = (".mp4", ".avi", ".mov")
MAX_PLAYER_MB = 40  # larger videos use the plain player

PLAYER = """
<link href="https://fonts.googleapis.com/css2?family=Noto+Nastaliq+Urdu&display=swap" rel="stylesheet">
<style>
body{margin:0;background:transparent}
.wrap{position:relative;max-width:800px;margin:0 auto;background:#000;border-radius:8px;overflow:hidden;
box-shadow:0 .3rem 1rem rgba(0,0,0,.15)}
video{width:100%;display:block;max-height:420px}
#sub{position:absolute;bottom:3rem;left:.5rem;right:.5rem;text-align:center;color:#fff;font-size:1.2rem;
font-weight:500;text-shadow:2px 2px 4px rgba(0,0,0,.7);padding:.5rem;background:rgba(0,0,0,.6);
border-radius:.25rem;display:none;font-family:'Segoe UI',Arial,sans-serif}
#sub.urdu{direction:rtl;font-family:'Noto Nastaliq Urdu',Arial,sans-serif;font-size:1.4rem;line-height:1.8}
</style>
<div class="wrap"><video id="v" controls src="data:__MIME__;base64,__B64__"></video><div id="sub" class="__CLS__"></div></div>
<script>
const subs=__SUBS__;const v=document.getElementById('v'),s=document.getElementById('sub');
v.ontimeupdate=()=>{const t=v.currentTime;const c=subs.find(x=>t>=x.start&&t<=x.end);
if(c){s.textContent=c.text;s.style.display='block'}else{s.style.display='none'}};
</script>
"""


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


def build(segments, target):
    srt, subs = [], []
    for i, seg in enumerate(segments, 1):
        text = seg.text.strip()
        if target:
            try:
                text = GoogleTranslator(source="auto", target=target).translate(text)
            except Exception:
                pass
        srt.append(f"{i}\n{fmt(seg.start)} --> {fmt(seg.end)}\n{text}\n")
        subs.append({"start": seg.start, "end": seg.end, "text": text})
    return "\n".join(srt), subs


def status(text, color):
    return f'<span class="status"><span class="dot" style="background:{color}"></span>{text}</span>'


_, mid, _ = st.columns([1, 4, 1])
with mid:
    res = st.session_state.get("result")
    with st.container(border=True):
        head = st.empty()
        body = st.empty()

    with st.container(border=True):
        st.markdown('<div class="ctitle">⬆️ Upload Media</div>', unsafe_allow_html=True)
        uploaded = st.file_uploader("Select File", type=["mp4", "avi", "mov", "mp3", "wav", "ogg", "m4a"],
                                    help="Supported formats: MP4, AVI, MOV, MP3, WAV, OGG, M4A")
        choice = st.selectbox("Target Language", list(LANGS))
        go = st.button("Generate Subtitles")

    ext = os.path.splitext(uploaded.name)[1].lower() if uploaded else ""

    if uploaded and go:
        head.markdown('<div class="ctitle">▶️ Video Player' + status("Generating subtitles...", "#f6c23e")
                      + "</div>", unsafe_allow_html=True)
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "input" + ext)
            with open(src, "wb") as f:
                f.write(uploaded.getbuffer())
            try:
                with st.spinner("Transcribing with Whisper..."):
                    segs, info = load_model().transcribe(load_audio(src))
                    segs = list(segs)
                code = LANGS[choice]
                with st.spinner("Creating subtitles..."):
                    srt, subs = build(segs, None if code == info.language else code)
            except Exception as e:
                st.error(f"Error: {e}")
                st.stop()
            with open(os.path.join(tmp, "subs.srt"), "w", encoding="utf-8") as f:
                f.write(srt)
            burned = None
            if ext in VIDEO_EXT:
                with st.spinner("Embedding subtitles into the video..."):
                    r = subprocess.run([FFMPEG, "-y", "-i", "input" + ext, "-vf", "subtitles=subs.srt",
                                        "-c:a", "copy", "output.mp4"], cwd=tmp, capture_output=True)
                    outp = os.path.join(tmp, "output.mp4")
                    if r.returncode == 0 and os.path.exists(outp):
                        burned = open(outp, "rb").read()
        res = {"srt": srt, "subs": subs, "burned": burned, "lang": code, "name": uploaded.name}
        st.session_state["result"] = res

    # Video player card
    if uploaded:
        label = status("Subtitles ready", "#4e73df") if res else status("Video uploaded", "#1cc88a")
        head.markdown('<div class="ctitle">▶️ Video Player' + label + "</div>", unsafe_allow_html=True)
        with body.container():
            size_mb = uploaded.size / 1e6
            if res and ext in VIDEO_EXT and size_mb <= MAX_PLAYER_MB:
                html = (PLAYER.replace("__MIME__", uploaded.type or "video/mp4")
                        .replace("__B64__", base64.b64encode(uploaded.getvalue()).decode())
                        .replace("__CLS__", "urdu" if res["lang"] == "ur" else "")
                        .replace("__SUBS__", json.dumps(res["subs"]).replace("</", "<\\/")))
                components.html(html, height=440)
            elif ext in VIDEO_EXT:
                st.video(uploaded)
            else:
                st.audio(uploaded)
    else:
        head.markdown('<div class="ctitle">▶️ Video Player' + status("No video uploaded", "#adb5bd")
                      + "</div>", unsafe_allow_html=True)
        body.markdown('<div class="ph"><div class="ico">🎞️</div>Upload a video to get started</div>',
                      unsafe_allow_html=True)

    # Results card
    if res:
        with st.container(border=True):
            st.markdown('<div class="ctitle">⬇️ Download Results</div>', unsafe_allow_html=True)
            if res["burned"]:
                st.download_button("Download Subtitled Video", res["burned"], "subtitled_" + res["name"],
                                   mime="video/mp4", type="primary")
            st.download_button("Download Subtitles Only (.SRT)", res["srt"], "subtitles.srt")
            with st.expander("Preview subtitles text"):
                st.text(res["srt"])

st.markdown('<div class="foot">© 2026 Subtitle Generator. All rights reserved.</div>', unsafe_allow_html=True)
