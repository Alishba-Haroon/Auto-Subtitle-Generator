import os
import subprocess
import tempfile

import numpy as np
import streamlit as st
from deep_translator import GoogleTranslator
from faster_whisper import WhisperModel

st.set_page_config(page_title="Auto Subtitle Generator", page_icon="🎬")
st.title("🎬 Auto Subtitle Generator")
st.caption("Whisper transcription, translation, SRT download and subtitle embedding with FFmpeg")

LANGS = {"Same as spoken": None, "English": "en", "Urdu": "ur", "Hindi": "hi",
         "Arabic": "ar", "French": "fr", "Spanish": "es", "German": "de"}


@st.cache_resource
def load_model():
    return WhisperModel("tiny", device="cpu", compute_type="int8")


def load_audio(path):
    # Decode with FFmpeg directly (avoids the PyAV decoder that crashes on Python 3.14)
    cmd = ["ffmpeg", "-nostdin", "-i", path, "-f", "s16le",
           "-ac", "1", "-ar", "16000", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.int16).astype(np.float32) / 32768.0


def fmt(t):
    h, m, s = int(t // 3600), int(t % 3600 // 60), int(t % 60)
    ms = int((t - int(t)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def make_srt(segments, target):
    out = []
    for i, seg in enumerate(segments, 1):
        text = seg.text.strip()
        if target:
            try:
                text = GoogleTranslator(source="auto", target=target).translate(text)
            except Exception:
                pass  # keep original text if translation fails
        out.append(f"{i}\n{fmt(seg.start)} --> {fmt(seg.end)}\n{text}\n")
    return "\n".join(out)


uploaded = st.file_uploader("Upload a video or audio file",
                            type=["mp4", "avi", "mov", "mp3", "wav", "ogg", "m4a"])
choice = st.selectbox("Subtitle language", list(LANGS))

if uploaded and st.button("Generate subtitles"):
    with tempfile.TemporaryDirectory() as tmp:
        ext = os.path.splitext(uploaded.name)[1].lower()
        src = os.path.join(tmp, "input" + ext)
        with open(src, "wb") as f:
            f.write(uploaded.getbuffer())

        with st.spinner("Transcribing with Whisper..."):
            segs, info = load_model().transcribe(load_audio(src))
            segs = list(segs)
        with st.spinner("Creating subtitles..."):
            srt = make_srt(segs, LANGS[choice])
        with open(os.path.join(tmp, "subs.srt"), "w", encoding="utf-8") as f:
            f.write(srt)

        video_bytes = None
        if ext in (".mp4", ".avi", ".mov"):
            with st.spinner("Embedding subtitles with FFmpeg..."):
                r = subprocess.run(
                    ["ffmpeg", "-y", "-i", "input" + ext, "-vf", "subtitles=subs.srt",
                     "-c:a", "copy", "output.mp4"],
                    cwd=tmp, capture_output=True)
                out_path = os.path.join(tmp, "output.mp4")
                if r.returncode == 0 and os.path.exists(out_path):
                    with open(out_path, "rb") as f:
                        video_bytes = f.read()
        st.session_state["result"] = {"srt": srt, "video": video_bytes,
                                      "lang": info.language}

res = st.session_state.get("result")
if res:
    st.success(f"Done! Detected spoken language: {res['lang']}")
    st.text_area("Subtitles preview", res["srt"], height=250)
    st.download_button("Download .srt", res["srt"], "subtitles.srt")
    if res["video"]:
        st.video(res["video"])
        st.download_button("Download video with subtitles", res["video"],
                           "subtitled.mp4", mime="video/mp4")
