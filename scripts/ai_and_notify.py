#!/usr/bin/env python3
r"""
Live AI Engine (Gemini API + Local Ollama/KLLM/OpenAI-compatible) and
Mobile Notification Engine (Telegram Bot + Email SMTP) for Command Center v5.
Zero external dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import json
import re
import smtplib
import urllib.parse
import urllib.request
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = ROOT / "state" / "settings.json"
UA = "PersonalAICommandCenter/5.0"

DEFAULT_SETTINGS: dict[str, Any] = {
    "ai_provider": "gemini",
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
    "local_base_url": "http://127.0.0.1:11434/v1",
    "local_api_key": "ollama",
    "local_model": "qwen2.5:14b",
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 587,
    "smtp_user": "",
    "smtp_password": "",
    "email_to": "",
}


def load_settings() -> dict[str, Any]:
    cfg = dict(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        try:
            saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            cfg.update(saved)
        except Exception:
            pass
    return cfg


def load_public_settings() -> dict[str, Any]:
    """Return settings with sensitive keys masked for safe frontend rendering."""
    cfg = load_settings()
    out = dict(cfg)
    for secret_key in ("gemini_api_key", "local_api_key", "telegram_bot_token", "smtp_password"):
        val = str(out.get(secret_key, ""))
        out[f"has_{secret_key}"] = bool(val)
        out[secret_key] = ("•" * 8 + val[-4:]) if len(val) > 4 else ("•" * len(val))
    return out


def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    cfg = load_settings()
    for k, v in updates.items():
        if k not in DEFAULT_SETTINGS:
            continue
        val_str = str(v).strip() if v is not None else ""
        # Don't overwrite secrets with masked placeholders
        if k in ("gemini_api_key", "local_api_key", "telegram_bot_token", "smtp_password") and "•" in val_str:
            continue
        cfg[k] = int(val_str) if k == "smtp_port" and val_str.isdigit() else val_str
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return load_public_settings()


def call_llm(prompt: str, system_instruction: str = "") -> str:
    cfg = load_settings()
    provider = cfg.get("ai_provider", "gemini")

    if provider == "gemini":
        api_key = str(cfg.get("gemini_api_key", "")).strip()
        if not api_key:
            raise ValueError("يرجى إضافة مفتاح Gemini API في تبويب «⚙️ الإعدادات والأتمتة» أولاً (مجاني من Google AI Studio)، أو التحويل لمزود محلي Ollama/KLLM.")
        model = str(cfg.get("gemini_model", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
        body: dict[str, Any] = {"contents": [{"parts": [{"text": prompt}]}]}
        if system_instruction:
            body["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": UA},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()

    # OpenAI-compatible (Ollama / KLLM / Groq)
    base_url = str(cfg.get("local_base_url", "http://127.0.0.1:11434/v1")).rstrip("/")
    api_key = str(cfg.get("local_api_key", "ollama")).strip() or "ollama"
    model = str(cfg.get("local_model", "qwen2.5:14b")).strip()
    messages = []
    if system_instruction:
        messages.append({"role": "system", "content": system_instruction})
    messages.append({"role": "user", "content": prompt})
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps({"model": model, "messages": messages, "temperature": 0.4}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def fetch_url_text(url: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    m_title = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    title = re.sub(r"\s+", " ", m_title.group(1)).strip() if m_title else url
    cleaned = re.sub(r"<(script|style|noscript)[^>]*>[\s\S]*?</\1>", " ", html, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return title, cleaned[:8000]


def send_telegram(message: str) -> str:
    cfg = load_settings()
    token = str(cfg.get("telegram_bot_token", "")).strip()
    chat_id = str(cfg.get("telegram_chat_id", "")).strip()
    if not token or not chat_id:
        raise ValueError("يرجى إدخال Telegram Bot Token و Chat ID في تبويب «⚙️ الإعدادات» أولاً.")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": message[:4000], "disable_web_page_preview": True}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    if not res.get("ok"):
        raise ValueError(f"Telegram API error: {res}")
    return "تم إرسال الإشعار إلى Telegram بنجاح!"


def send_email(subject: str, body: str) -> str:
    cfg = load_settings()
    host = str(cfg.get("smtp_host", "smtp.gmail.com")).strip()
    port = int(cfg.get("smtp_port", 587))
    user = str(cfg.get("smtp_user", "")).strip()
    pwd = str(cfg.get("smtp_password", "")).strip()
    to_addr = str(cfg.get("email_to", "")).strip() or user
    if not user or not pwd or not to_addr:
        raise ValueError("يرجى إدخال بيانات البريد الإلكتروني (SMTP User & App Password) في تبويب «⚙️ الإعدادات».")
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to_addr
    with smtplib.SMTP(host, port, timeout=20) as server:
        server.starttls()
        server.login(user, pwd)
        server.sendmail(user, [to_addr], msg.as_string())
    return f"تم إرسال البريد بنجاح إلى {to_addr}!"
