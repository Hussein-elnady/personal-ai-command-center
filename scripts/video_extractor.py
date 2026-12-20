#!/usr/bin/env python3
"""
Short-form video & Reel extractor (YouTube Shorts, YouTube, Facebook Reels, Instagram Reels).
Uses locally installed yt-dlp + ffmpeg and optional Gemini multimodal audio transcription fallback
when captions/subtitles are missing (duration <= 180s).
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from ai_and_notify import assert_safe_public_url, load_settings

_FALLBACK_YTDLP = Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python312" / "Scripts" / "yt-dlp.exe"
_FALLBACK_FFMPEG = Path(r"C:\Windows\System32\ffmpeg.exe")

ALLOWED_VIDEO_HOSTS = (
    "youtube.com",
    "youtu.be",
    "m.youtube.com",
    "www.youtube.com",
    "facebook.com",
    "www.facebook.com",
    "m.facebook.com",
    "fb.watch",
    "instagram.com",
    "www.instagram.com",
)


def _find_ytdlp() -> str | None:
    found = shutil.which("yt-dlp")
    if found:
        return found
    if _FALLBACK_YTDLP.exists():
        return str(_FALLBACK_YTDLP)
    return None


def _find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    if _FALLBACK_FFMPEG.exists():
        return str(_FALLBACK_FFMPEG)
    return None


def detect_video_platform(url: str) -> str | None:
    """Return video platform tag if URL is a supported Reel/video URL, else None."""
    raw = str(url or "").strip()
    if not raw:
        return None
    try:
        parsed = urllib.parse.urlparse(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()

    if host in ("youtu.be",) or host.endswith("youtube.com"):
        if "/shorts/" in path:
            return "youtube_shorts"
        if "/watch" in path or host == "youtu.be" or "/live/" in path:
            return "youtube"
    if host == "fb.watch" or host.endswith("facebook.com"):
        if "/reel/" in path or "/reels/" in path or "/share/r/" in path or "/share/v/" in path or "/watch" in path or host == "fb.watch":
            return "facebook_reel"
    if host.endswith("instagram.com"):
        if "/reel/" in path or "/reels/" in path or "/p/" in path or "/tv/" in path:
            return "instagram_reel"
    return None


def clean_vtt_text(vtt_content: str) -> str:
    """Convert VTT/SRT subtitle content into deduplicated clean plain text."""
    lines = []
    seen = set()
    for ln in vtt_content.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.upper().startswith(("WEBVTT", "KIND:", "LANGUAGE:", "NOTE ")):
            continue
        if "-->" in s or re.match(r"^\d+$", s):
            continue
        s = re.sub(r"<[^>]+>", "", s)
        s = re.sub(r"\s+", " ", s).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        lines.append(s)
    return "\n".join(lines)[:14000]


def format_duration(seconds: int | float | None) -> str:
    if seconds is None:
        return ""
    try:
        sec = max(0, int(seconds))
    except (TypeError, ValueError):
        return ""
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _transcribe_audio_with_gemini(audio_path: Path) -> str:
    """Transcribe a compact audio clip using Gemini multimodal generateContent API."""
    settings = load_settings()
    api_key = str(settings.get("gemini_api_key") or "").strip()
    model = str(settings.get("gemini_model") or "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    if not api_key:
        return ""
    raw = audio_path.read_bytes()
    if not raw or len(raw) > 15 * 1024 * 1024:
        return ""
    b64 = base64.b64encode(raw).decode("ascii")
    mime = "audio/mpeg" if audio_path.suffix.lower() == ".mp3" else "audio/mp4"
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
    body = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "فرّغ الكلام الموجود في هذا المقطع الصوتي بدقة بنفس لغته (عربي أو إنجليزي أو مختلط). "
                            "أخرج النص المفرّغ فقط بدون أي مقدمات أو تعليقات."
                        )
                    },
                    {"inlineData": {"mimeType": mime, "data": b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.1},
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "\n".join(str(p.get("text") or "") for p in parts if p.get("text")).strip()[:14000]


def extract_reel_context(url: str, max_comments: int = 20, max_duration_sec: int = 180) -> dict[str, Any]:
    """
    Extract metadata, captions/transcript, optional Gemini audio transcription, and top comments
    from a public YouTube/Shorts, Facebook Reel, or Instagram Reel URL.
    """
    clean_url = str(url or "").strip()
    assert_safe_public_url(clean_url)
    platform = detect_video_platform(clean_url)
    if not platform:
        return {"ok": False, "needs_paste": False, "error": "الرابط لا ينتمي لمنصة فيديو/ريلز مدعومة."}

    ytdlp = _find_ytdlp()
    if not ytdlp:
        return {
            "ok": False,
            "needs_paste": True,
            "platform": platform,
            "error": "أداة yt-dlp غير موجودة على الجهاز — انسخ نص المنشور أو التفريغ والتعليقات يدويًا.",
        }

    with tempfile.TemporaryDirectory(prefix="cc_reel_") as tmpdir:
        tmp = Path(tmpdir)
        meta_cmd = [
            ytdlp,
            "--no-playlist",
            "--no-warnings",
            "--skip-download",
            "--dump-single-json",
            "--write-comments",
            "--write-sub",
            "--write-auto-sub",
            "--sub-lang",
            "ar,en,ar-orig,en-orig",
            "--sub-format",
            "vtt",
            "--output",
            str(tmp / "reel.%(ext)s"),
        ]
        if platform.startswith("youtube"):
            meta_cmd += ["--extractor-args", f"youtube:max_comments={max_comments},all,10"]
        meta_cmd.append(clean_url)

        try:
            proc = subprocess.run(
                meta_cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=55,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "needs_paste": True,
                "platform": platform,
                "error": "انتهى وقت سحب بيانات الفيديو. يمكنك لصق النص والتعليقات في الخانة الاختيارية.",
            }

        if proc.returncode != 0 or not (proc.stdout or "").strip():
            err_snippet = (proc.stderr or proc.stdout or "unknown error").strip()[:220]
            return {
                "ok": False,
                "needs_paste": True,
                "platform": platform,
                "error": (
                    f"تعذر سحب الريل مباشرةً ({err_snippet}). "
                    "غالبًا المنشور خاص أو محمي بتسجيل دخول — انسخ الوصف/التعليقات في الخانة الاختيارية بالأسفل."
                ),
            }

        # Parse JSON (yt-dlp may print one JSON object)
        info: dict[str, Any] = {}
        try:
            info = json.loads(proc.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            return {
                "ok": False,
                "needs_paste": True,
                "platform": platform,
                "error": "تعذر قراءة بيانات الريل المستخرجة. يمكنك لصق النص والتعليقات يدويًا.",
            }

        title = str(info.get("title") or "").strip() or "Reel / Short Video"
        uploader = str(info.get("uploader") or info.get("channel") or "").strip()
        description = str(info.get("description") or "").strip()[:4000]
        duration = info.get("duration")
        duration_label = format_duration(duration)
        raw_comments = info.get("comments") or []
        comments: list[str] = []
        for c in raw_comments[:max_comments]:
            if not isinstance(c, dict):
                continue
            author = str(c.get("author") or "user").strip()
            txt = re.sub(r"\s+", " ", str(c.get("text") or "")).strip()
            if txt:
                comments.append(f"- **{author}**: {txt[:360]}")

        # 1) Try reading downloaded subtitle/caption files
        transcript = ""
        transcript_source = "description_only"
        vtt_files = sorted(tmp.glob("*.vtt"))
        if vtt_files:
            # Prefer Arabic if available, else first file
            chosen = next((f for f in vtt_files if ".ar" in f.name.lower()), vtt_files[0])
            transcript = clean_vtt_text(chosen.read_text(encoding="utf-8", errors="replace"))
            if transcript:
                transcript_source = "captions"

        # 2) Audio transcription fallback via Gemini if no captions and short enough
        dur_sec = int(duration) if isinstance(duration, (int, float)) else 0
        if not transcript and dur_sec and dur_sec <= max_duration_sec:
            ffmpeg = _find_ffmpeg()
            if ffmpeg:
                audio_out = tmp / "audio_clip.mp3"
                dl_cmd = [
                    ytdlp,
                    "--no-playlist",
                    "--no-warnings",
                    "-f",
                    "bestaudio/best",
                    "--extract-audio",
                    "--audio-format",
                    "mp3",
                    "--audio-quality",
                    "64K",
                    "--ffmpeg-location",
                    os.path.dirname(ffmpeg),
                    "--output",
                    str(tmp / "audio_clip.%(ext)s"),
                    clean_url,
                ]
                try:
                    dl_proc = subprocess.run(dl_cmd, capture_output=True, text=True, timeout=65)
                    if dl_proc.returncode == 0:
                        candidates = list(tmp.glob("audio_clip*.mp3"))
                        if candidates:
                            audio_out = candidates[0]
                            tr = _transcribe_audio_with_gemini(audio_out)
                            if tr:
                                transcript = tr
                                transcript_source = "gemini_audio"
                except Exception:
                    pass

        return {
            "ok": True,
            "platform": platform,
            "media_type": "reel",
            "url": clean_url,
            "title": title,
            "uploader": uploader,
            "duration": duration,
            "duration_label": duration_label,
            "description": description,
            "transcript": transcript,
            "transcript_source": transcript_source,
            "comments": comments,
            "comment_count": len(comments),
            "needs_paste": False,
        }
