# ⚡ Personal AI Intelligence & Content Command Center

A **zero-dependency, local-first Python Command Center** for monitoring multi-source intelligence (**X/Twitter, LinkedIn + Inbox, PubMed/EuropePMC, arXiv, GitHub, Hacker News, Engineering Blogs**), drafting human-in-the-loop content, managing AI Agent Skills, exporting LinkedIn Carousels, and resolving academic citations (`APA 7th` + `BibTeX` + Open-Access `PDF`).

- **Zero external dependencies for core `scripts/`** (Python 3.10+ standard library only). Optional `agents/` pipeline & MCP server use `requirements.txt` (`langgraph`, `mcp`, `httpx`).
- **100% Local-First & Private**: Your API keys, DMs, drafts, and notes stay on your machine (`.gitignore` excludes all personal data).
- **Human-in-the-Loop by Design**: Never auto-posts tweets, LinkedIn comments, or DMs.

---

## ✨ Key Features
1. **⚡ Today Cockpit**: 5-minute morning routine with Quick Actions, clickable KPIs, conditional attention alerts, Top 5 unread cards, and Quick Publish Queue.
2. **🔥 Smart Atomic Feed**: Automatically splits digests into independent cards (`⭐ Star`, `✓ Mark Read`, `✍️ Promote to Draft`, `🧠 Save to Knowledge Base`, `🎨 Send to Carousel`, and `📖 Two-Layer Deep Report`).
3. **📚 Academic Research Tools**: Instant `APA 7th` + `BibTeX` citation resolver (PubMed PMID, arXiv ID, DOI) and one-click Open-Access PDF downloader into `papers/`.
4. **✍️ Drafts Studio**: Two-variant reply/post switcher (`⚡ Short` vs `🧠 Deep`), original post context banner, live character counter (`280` char X alert), inline editor, New Draft composer (`X`, `LinkedIn`, `General`), and live AI Rewrite.
5. **🎨 LinkedIn Carousel Studio**: Branded multi-slide visual builder with 3 themes and one-click print-ready PDF export.
6. **🛠️ Action Lab & Weekly Trend Radar**: Structured project blueprints, tool comparison tables, and step-by-step playbooks.
7. **🧩 Skills Manager**: Inspect, edit, temporarily disable, or safely delete AI Agent `SKILL.md` files (with trash & restore).
8. **🤖 Live AI & Mobile Alerts**: Built-in settings panel for **Gemini API** or local **Ollama / KLLM**, **Telegram Bot / Email** notifications, and daily Windows Task Scheduler (`scripts/setup_schedule.ps1`).
9. **⚛️ Modern React + Vite UI (v7.0)**: Clean 5-section RTL dark/light SPA (`web/`), built automatically into `dashboard/` by `Start-Manager.bat`, featuring **Top 5 Signal Funnel (`0–100`)**, **`Ctrl+K` Global Search** (`/api/search`), **Decision Tracker** (`/api/decisions`), **Activity & Archive Log**, and **In-App Schedule Time Picker** (`/api/schedule/set`).
10. **🎬 URL & Reels Analyzer (Optional)**: Paste any article, X/LinkedIn post (with optional comments paste fallback), **YouTube Shorts**, **Facebook Reel**, or **Instagram Reel** URL to extract captions/comments/audio (via local `yt-dlp` + `ffmpeg` + Gemini transcription fallback) and produce a structured 4-section analysis with 1-click funnel buttons.

---

## 🚀 Quick Start (3 Steps)

### 1. Clone, Setup & Launch
- **Optional (Recommended for v6 LangGraph Multi-Agent & FastMCP Server):**
  ```bash
  python -m venv .venv
  # Windows:
  .venv\Scripts\pip install -r requirements.txt
  # macOS / Linux:
  .venv/bin/pip install -r requirements.txt
  ```
- **Launch Dashboard:**
  - **Windows:** Double-click `Start-Manager.bat` (auto-detects `.venv`)
  - **macOS / Linux:** Run `chmod +x start.sh && ./start.sh`
- **Connect as an MCP Server (Antigravity / Claude Desktop):**
  ```json
  {
    "mcpServers": {
      "command-center": {
        "command": "path/to/.venv/Scripts/python.exe",
        "args": ["path/to/agents/mcp_server.py"]
      }
      // On macOS / Linux, use: "path/to/.venv/bin/python"
    }
  }
  ```

On first launch, the app automatically copies `config/*.example.*` into `config/` and opens **`http://127.0.0.1:8765`** in your browser!

### 2. Personalize Your Config
Edit `config/accounts.json`, `config/linkedin.json`, and `config/sources.json` with your own `@handle`, brand tagline, X Lists, and research/GitHub search queries.

### 3. Configure Live AI, Gmail (IMAP/SMTP) & X / LinkedIn (Standalone — No Antigravity Required)
Open **`⚙️ الإعدادات والأتمتة` (Settings)** inside the Dashboard:
- **AI Engine:** Add a free **Gemini API Key** (from Google AI Studio) or local **Ollama** URL.
- **Gmail (Read Inbox + Send Alerts):** Enter your Gmail address and a 16-character **Google App Password** (from Google Account -> Security -> 2-Step Verification -> App passwords). Click **📥 سحب الوارد الآن (IMAP)** in Settings or Inbox to pull and triage emails directly!
- **X (Twitter) & LinkedIn (1-Click Clipper):** Open **🔥 الخلاصة الذكية (Smart Feed)** -> expand **🌐 سحب من X و LinkedIn و Gmail** -> drag **`📌 X / LinkedIn Clipper`** to your Chrome Bookmarks Bar. Whenever you're browsing X or LinkedIn logged in, click the bookmarklet once to import visible posts straight into Smart Feed & Drafts Studio!
- **Research & Tech:** Click **🔄 اسحب الجديد الآن** to fetch fresh papers (`PubMed`, `arXiv`), `GitHub` repos, and `Hacker News` stories immediately.

---

## 🇪🇬 تشغيل سريع بالعربية
1. نزّل المشروع وشغّل **`Start-Manager.bat`** (على ويندوز) أو **`./start.sh`** (على ماك/لينكس).
2. عند أول تشغيل، ينشئ البرنامج ملفات الإعدادات تلقائياً من قوالب `config/*.example.*` ويفتح لوحة التحكم على `http://127.0.0.1:8765`.
3. عدّل اسم حسابك ومجالاتك في `config/accounts.json`، وأضف مفتاح `Gemini API` وبريدك + **Google App Password** من تبويب **⚙️ الإعدادات** لتفعيل الذكاء الاصطناعي وقراءة إيميلات Gmail (IMAP) مباشرة.
4. لسحب منشورات **X (تويتر)** و**LinkedIn** بدون Antigravity: اسحب زر **`📌 X / LinkedIn Clipper`** من تبويب **🔥 الخلاصة الذكية** إلى شريط المفضلة في Chrome، واضغط عليه ضغطة واحدة وأنت تتصفح حسابك.
5. جميع بياناتك الخاصة، ومفاتيحك، ومسوداتك محمية تماماً داخل `.gitignore` ولا تُرفع أبداً عند نشر الكود.

---

## 📄 License
Licensed under the **MIT License** — see [LICENSE](LICENSE).
