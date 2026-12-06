#!/usr/bin/env python3
r"""
Live AI Engine (Gemini API + Local Ollama/KLLM/OpenAI-compatible) and
Mobile Notification Engine (Telegram Bot + Email SMTP) for Command Center v5.
Zero external dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import smtplib
import socket
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import weakref
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = ROOT / "state" / "settings.json"
_DEFAULT_ROOT = ROOT
_DEFAULT_SETTINGS_PATH = SETTINGS_PATH
SETTINGS_LOCK = threading.RLock()
UA = "PersonalAICommandCenter/5.0"
MAX_FETCH_TEXT_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5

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
    "imap_host": "imap.gmail.com",
}


def _get_settings_path() -> Path:
    if SETTINGS_PATH != _DEFAULT_SETTINGS_PATH:
        return SETTINGS_PATH
    if ROOT != _DEFAULT_ROOT:
        return ROOT / "state" / "settings.json"
    return SETTINGS_PATH


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically write text to `path` via a unique temp file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    opened = False
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as fh:
            opened = True
            fh.write(content)
            fh.flush()
        os.replace(tmp_path, path)
    except BaseException:
        if not opened:
            try:
                os.close(fd)
            except OSError:
                pass
        tmp_path.unlink(missing_ok=True)
        raise


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    candidates: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = [ip_obj]
    mapped = getattr(ip_obj, "ipv4_mapped", None)
    if mapped is not None:
        candidates.append(mapped)
    return any(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or (not addr.is_global)
        for addr in candidates
    )


def assert_safe_public_url(url: str) -> str:
    """SSRF Guard: allow only public HTTP/HTTPS hosts; block localhost & private/internal IPs."""
    if not isinstance(url, str):
        raise ValueError("رابط غير صالح (يُسمح فقط بـ http:// أو https://).")
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("رابط غير صالح (يُسمح فقط بـ http:// أو https://).")
    parsed = urllib.parse.urlparse(cleaned)
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("منفذ الرابط غير صالح.") from exc

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("رابط غير صالح (يُسمح فقط بـ http:// أو https://).")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("تم حظر الرابط أمنياً (لا يُسمح ببيانات الاعتماد داخل الرابط).")

    host = parsed.hostname.rstrip(".").lower()
    if (
        not host
        or host in ("localhost", "0.0.0.0", "::", "::1", "internal")
        or host.endswith(".local")
        or host.endswith(".localhost")
        or host.endswith(".internal")
    ):
        raise ValueError("تم حظر الرابط أمنياً (SSRF Guard: لا يُسمح بالعناوين المحلية).")

    # Check literal IPs directly before DNS lookup
    try:
        literal_ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        literal_ip = None
    if literal_ip is not None and _is_blocked_ip(literal_ip):
        raise ValueError("تم حظر الرابط أمنياً (SSRF Guard: عنوان IP خاص أو محلي).")

    try:
        infos = socket.getaddrinfo(
            host,
            port or (443 if scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise ValueError(f"تعذر الوصول للنطاق: {host}") from exc

    if not infos:
        raise ValueError(f"تعذر الوصول للنطاق: {host}")

    for info in infos:
        ip_str = str(info[4][0]).split("%")[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if _is_blocked_ip(ip_obj):
            raise ValueError("تم حظر الرابط أمنياً (SSRF Guard: عنوان IP خاص أو محلي).")

    return cleaned


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """HTTP redirect handler that validates every redirect hop against SSRF rules."""

    def __init__(self, max_redirects: int = MAX_REDIRECTS) -> None:
        super().__init__()
        self.max_redirects = max_redirects
        self._redirect_counts: weakref.WeakKeyDictionary[Any, int] = weakref.WeakKeyDictionary()

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if code not in (301, 302, 303, 307, 308):
            return None
        redirects = self._redirect_counts.get(req, 0) + 1
        self._redirect_counts[req] = redirects
        if redirects > self.max_redirects:
            if fp is not None:
                try:
                    fp.close()
                except Exception:
                    pass
            raise ValueError(f"تم تجاوز الحد الأقصى لإعادة التوجيه ({self.max_redirects}).")
        target_url = urllib.parse.urljoin(req.full_url, newurl)
        try:
            safe_target = assert_safe_public_url(target_url)
        except Exception:
            if fp is not None:
                try:
                    fp.close()
                except Exception:
                    pass
            raise
        new_req = super().redirect_request(req, fp, code, msg, headers, safe_target)
        if new_req is not None:
            self._redirect_counts[new_req] = redirects
        return new_req


_SafeRedirectHandler = SafeRedirectHandler


def safe_fetch_url_bytes(
    url: str,
    *,
    timeout: int = 20,
    max_bytes: int = MAX_FETCH_TEXT_BYTES,
    headers: dict[str, str] | None = None,
    max_redirects: int = MAX_REDIRECTS,
) -> tuple[bytes, str]:
    """Fetch URL bytes safely with SSRF validation on every redirect hop and bounded reads."""
    safe_url = assert_safe_public_url(url)
    req_headers = {"User-Agent": UA}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(safe_url, headers=req_headers)
    opener = urllib.request.build_opener(SafeRedirectHandler(max_redirects=max_redirects))
    with opener.open(req, timeout=timeout) as resp:
        cl_header = resp.headers.get("Content-Length") if getattr(resp, "headers", None) else None
        if cl_header:
            try:
                if int(str(cl_header).strip()) > max_bytes:
                    raise ValueError(f"حجم الاستجابة يتجاوز الحد الأقصى المسموح ({max_bytes} بايت).")
            except ValueError as exc:
                if "الحد الأقصى" in str(exc):
                    raise
        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ValueError(f"حجم الاستجابة يتجاوز الحد الأقصى المسموح ({max_bytes} بايت).")
        final_url = resp.geturl() if hasattr(resp, "geturl") else safe_url
        return raw, final_url


def _coerce_smtp_port(val: Any, default: int = 587) -> int:
    if isinstance(val, bool) or isinstance(val, float):
        return default
    if isinstance(val, int):
        return val if 1 <= val <= 65535 else default
    if isinstance(val, str):
        s = val.strip()
        if re.fullmatch(r"\d+", s):
            p = int(s)
            return p if 1 <= p <= 65535 else default
    return default


def _parse_strict_smtp_port(val: Any) -> int:
    if isinstance(val, bool) or isinstance(val, float):
        raise ValueError("منفذ SMTP غير صالح (يجب أن يكون رقماً صحيحاً بين 1 و 65535).")
    if isinstance(val, int):
        port = val
    elif isinstance(val, str):
        s = val.strip()
        if not re.fullmatch(r"\d+", s):
            raise ValueError("منفذ SMTP غير صالح (يجب أن يكون رقماً صحيحاً بين 1 و 65535).")
        port = int(s)
    else:
        raise ValueError("منفذ SMTP غير صالح (يجب أن يكون رقماً صحيحاً بين 1 و 65535).")
    if not (1 <= port <= 65535):
        raise ValueError("منفذ SMTP خارج النطاق المسموح (1–65535).")
    return port


def _read_http_error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read(65536).decode("utf-8", errors="replace").strip()
    except Exception:
        raw = ""
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, dict) and err.get("message"):
                    return str(err["message"])
                if parsed.get("message"):
                    return str(parsed["message"])
                if parsed.get("detail"):
                    return str(parsed["detail"])
        except Exception:
            pass
        return raw[:300]
    return str(exc.reason or "HTTP error")


def load_settings() -> dict[str, Any]:
    with SETTINGS_LOCK:
        cfg = dict(DEFAULT_SETTINGS)
        settings_path = _get_settings_path()
        if settings_path.exists():
            try:
                saved = json.loads(settings_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg.update(saved)
            except Exception:
                pass
        cfg["smtp_port"] = _coerce_smtp_port(cfg.get("smtp_port"), 587)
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
    if not isinstance(updates, dict):
        raise ValueError("تنسيق الإعدادات غير صالح.")
    with SETTINGS_LOCK:
        cfg = load_settings()
        for k, v in updates.items():
            if k not in DEFAULT_SETTINGS:
                continue
            if k == "smtp_port":
                if v is None or (isinstance(v, str) and not v.strip()):
                    cfg["smtp_port"] = _coerce_smtp_port(cfg.get("smtp_port"), 587)
                else:
                    cfg["smtp_port"] = _parse_strict_smtp_port(v)
                continue
            val_str = str(v).strip() if v is not None else ""
            # Don't overwrite secrets with masked placeholders
            if k in ("gemini_api_key", "local_api_key", "telegram_bot_token", "smtp_password") and "•" in val_str:
                continue
            cfg[k] = val_str
        atomic_write_text(_get_settings_path(), json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
        return load_public_settings()


def call_llm(prompt: str, system_instruction: str = "") -> str:
    cfg = load_settings()
    provider = str(cfg.get("ai_provider") or "gemini").strip().lower()

    if provider == "gemini":
        api_key = str(cfg.get("gemini_api_key", "")).strip()
        if not api_key:
            raise ValueError("يرجى إضافة مفتاح Gemini API في تبويب «⚙️ الإعدادات والأتمتة» أولاً (مجاني من Google AI Studio)، أو التحويل لمزود محلي Ollama/KLLM.")
        model = str(cfg.get("gemini_model", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"
        model = re.sub(r"^models/", "", model, flags=re.IGNORECASE).strip() or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
        body: dict[str, Any] = {"contents": [{"parts": [{"text": prompt}]}]}
        if system_instruction:
            body["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"خطأ Gemini API (HTTP {exc.code}): {_read_http_error_detail(exc)}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"تعذر الاتصال بـ Gemini API: {exc.reason}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"استجابة JSON غير صالحة من Gemini API: {exc}") from exc

        if not isinstance(data, dict):
            raise RuntimeError("استجابة غير صالحة من Gemini API.")
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            feedback = data.get("promptFeedback")
            reason = feedback.get("blockReason", "") if isinstance(feedback, dict) else ""
            raise RuntimeError(f"لم يُرجع Gemini أي استجابة{f' (السبب: {reason})' if reason else ''}.")
        cand0 = candidates[0] if isinstance(candidates[0], dict) else {}
        content = cand0.get("content") if isinstance(cand0.get("content"), dict) else {}
        parts = content.get("parts") if isinstance(content.get("parts"), list) else []
        text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text")).strip()
        if not text:
            finish_reason = cand0.get("finishReason", "")
            raise RuntimeError(
                f"أرجع Gemini استجابة فارغة{f' (finishReason: {finish_reason})' if finish_reason else ''}."
            )
        return text

    # OpenAI-compatible (Ollama / KLLM / Groq)
    base_url = str(cfg.get("local_base_url", "http://127.0.0.1:11434/v1") or "").strip().rstrip("/")
    parsed_base = urllib.parse.urlparse(base_url)
    try:
        _ = parsed_base.port
    except ValueError as exc:
        raise ValueError("منفذ رابط مزود LLM المحلي (local_base_url) غير صالح.") from exc
    if parsed_base.scheme.lower() not in ("http", "https") or not parsed_base.netloc:
        raise ValueError("رابط مزود LLM المحلي (local_base_url) غير صالح (يُسمح فقط بـ http:// أو https://).")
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
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"خطأ مزود LLM المحلي (HTTP {exc.code}): {_read_http_error_detail(exc)}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"تعذر الاتصال بمزود LLM المحلي: {exc.reason}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"استجابة JSON غير صالحة من مزود LLM المحلي: {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError("استجابة غير صالحة من مزود LLM المحلي.")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("لم يُرجع مزود LLM المحلي أي خيارات استجابة (choices فارغة).")
    choice0 = choices[0] if isinstance(choices[0], dict) else {}
    msg = choice0.get("message") if isinstance(choice0.get("message"), dict) else {}
    content = msg.get("content")
    if content is None or not str(content).strip():
        raise RuntimeError("أرجع مزود LLM المحلي محتوى فارغاً (content is None/empty).")
    return str(content).strip()


def fetch_url_text(url: str) -> tuple[str, str]:
    raw, final_url = safe_fetch_url_bytes(
        url,
        timeout=20,
        max_bytes=MAX_FETCH_TEXT_BYTES,
        headers={"User-Agent": UA},
    )
    html = raw.decode("utf-8", errors="replace")
    m_title = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    title = re.sub(r"\s+", " ", m_title.group(1)).strip() if m_title else final_url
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
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            res = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"خطأ Telegram API (HTTP {exc.code}): {_read_http_error_detail(exc)}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"تعذر الاتصال بـ Telegram API: {exc.reason}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"استجابة JSON غير صالحة من Telegram API: {exc}") from exc
    if not isinstance(res, dict) or not res.get("ok"):
        raise ValueError(f"Telegram API error: {res}")
    return "تم إرسال الإشعار إلى Telegram بنجاح!"


def send_email(subject: str, body: str) -> str:
    with SETTINGS_LOCK:
        cfg = dict(DEFAULT_SETTINGS)
        settings_path = _get_settings_path()
        if settings_path.exists():
            try:
                saved = json.loads(settings_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg.update(saved)
            except Exception:
                pass
    host = str(cfg.get("smtp_host", "smtp.gmail.com") or "").strip()
    if not host:
        raise ValueError("يرجى إدخال خادم SMTP (smtp_host) في تبويب «⚙️ الإعدادات».")
    raw_port = cfg.get("smtp_port", 587)
    if raw_port is None or (isinstance(raw_port, str) and not raw_port.strip()):
        raw_port = 587
    port = _parse_strict_smtp_port(raw_port)
    user = re.sub(r"[\r\n]+", "", str(cfg.get("smtp_user", "") or "")).strip()
    pwd = str(cfg.get("smtp_password", "") or "").strip()
    raw_to = str(cfg.get("email_to", "") or "").strip() or user
    to_addr = re.sub(r"[\r\n]+", "", raw_to).strip()
    clean_subject = re.sub(r"[\r\n]+", " ", str(subject or "")).strip()
    if not user or not pwd or not to_addr:
        raise ValueError("يرجى إدخال بيانات البريد الإلكتروني (SMTP User & App Password) في تبويب «⚙️ الإعدادات».")
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = clean_subject
    msg["From"] = user
    msg["To"] = to_addr
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            server.login(user, pwd)
            server.sendmail(user, [to_addr], msg.as_string())
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(user, pwd)
            server.sendmail(user, [to_addr], msg.as_string())
    return f"تم إرسال البريد بنجاح إلى {to_addr}!"
