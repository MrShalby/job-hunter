# AI Job Hunting Agent 🤖

A fully automated AI-powered job hunting system that scans company career pages, matches job listings to your profile using Groq LLM, and sends alerts via Telegram — **100% free to run**.

---

## Features

- 📄 **Resume Analysis** — Extracts skills, roles, and seniority from your PDF resume via Groq LLM
- 🐙 **GitHub Integration** — Analyzes your public repos to detect languages and frameworks
- 🏢 **Company Scanning** — Reads a CSV of companies and detects their career pages automatically
- 🎭 **JS-Aware Scraping** — Uses Playwright (headless Chromium) to render dynamic career pages
- 🤖 **AI Job Matching** — Scores each job 1–10 against your profile; only high-match jobs (≥7) are sent
- 📱 **Telegram Alerts** — Sends beautifully formatted job alerts to your Telegram chat
- 💾 **SQLite Storage** — Deduplicates jobs and prevents repeat notifications
- ⏰ **Auto-Scheduler** — Runs the full pipeline every 6 hours (configurable)

---

## Project Structure

```
job_hunt/
├── job_hunter/
│   ├── main.py                  # Pipeline orchestrator + entry point
│   ├── config.py                # Environment config (Pydantic)
│   ├── database.py              # SQLite data layer
│   ├── utils.py                 # Logging, HTTP session, helpers
│   ├── resume_analyzer.py       # PDF → LLM skill extraction
│   ├── github_analyzer.py       # GitHub API analyzer
│   ├── profile_builder.py       # Unified UserProfile builder
│   ├── company_finder.py        # CSV loader + country filter
│   ├── career_page_detector.py  # Detect /careers URLs
│   ├── job_scraper.py           # Playwright scraper
│   ├── job_matcher.py           # Groq LLM match scorer
│   ├── telegram_notifier.py     # Telegram Bot alerts
│   ├── scheduler.py             # Schedule-based loop
│   └── requirements.txt
├── companies.csv                # Company list (add your own!)
├── .env.example                 # Configuration template
└── README.md
```

---

## Prerequisites

- Python **3.11+**
- A **Groq API key** (free at [console.groq.com](https://console.groq.com))
- A **Telegram Bot** (created via [@BotFather](https://t.me/BotFather))
- Your public **GitHub username**
- Your **resume as a PDF** file

---

## Installation

### 1. Clone / set up the project

```bash
cd d:\projects\job_hunt
```

### 2. Create a virtual environment

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux / macOS
```

### 3. Install dependencies

```bash
pip install -r job_hunter/requirements.txt
```

### 4. Install Playwright browsers

```bash
playwright install chromium
```

---

## Configuration

### 1. Copy the example env file

```bash
copy .env.example .env
```

### 2. Fill in your `.env` values

| Variable | Required | Description |
|---|---|---|
| `GROQ_API_KEY` | ✅ | Get free at [console.groq.com](https://console.groq.com) |
| `TELEGRAM_BOT_TOKEN` | ✅ | From [@BotFather](https://t.me/BotFather) on Telegram |
| `TELEGRAM_CHAT_ID` | ✅ | Send `/start` to [@userinfobot](https://t.me/userinfobot) |
| `GITHUB_USERNAME` | ✅ | Your GitHub username |
| `COUNTRY` | ✅ | Target country, e.g. `Canada` |
| `RESUME_PATH` | ⬜ | Path to your PDF resume (default: `resume.pdf`) |
| `MATCH_SCORE_THRESHOLD` | ⬜ | Min LLM match score 1–10 (default: `7`) |
| `SCHEDULER_INTERVAL_HOURS` | ⬜ | Run every N hours (default: `6`) |
| `MAX_COMPANIES_PER_RUN` | ⬜ | Max companies to scan per run (default: `50`) |

### 3. Set up the Telegram Bot

1. Open Telegram and search for **@BotFather**
2. Send `/newbot` and follow the prompts to create your bot
3. Copy the **Bot Token** → paste into `TELEGRAM_BOT_TOKEN`
4. Search for **@userinfobot**, send `/start` to get your **Chat ID** → paste into `TELEGRAM_CHAT_ID`
5. Start your bot by sending it `/start` in Telegram

---

## Add Companies

Edit `companies.csv` in the project root. The included file has 40+ companies. Add your own:

```csv
company_name,website,country
Your Company,https://yourcompany.com,Canada
```

> **Tip:** The `country` column is case-insensitive and must match your `COUNTRY` env variable.

---

## Running the Agent

Place your PDF resume at the path specified in `RESUME_PATH` (default: `d:\projects\job_hunt\resume.pdf`), then:

```bash
cd job_hunter
python main.py
```

The agent will:
1. Run the full pipeline **immediately**
2. Then repeat **every 6 hours** (or your configured interval)
3. Send Telegram alerts for any new high-match jobs

Stop with **Ctrl+C**.

---

## How It Works

```
resume.pdf ──► ResumeAnalyzer (Groq LLM)
                     │
github_username ─► GitHubAnalyzer (GitHub API)
                     │
              ProfileBuilder ──► UserProfile
                                      │
companies.csv ─► CompanyFinder        │
                     │                │
              CareerPageDetector      │
                     │                │
              JobScraper (Playwright) │
                     │                │
              JobMatcher (Groq LLM) ◄─┘
                     │
           score ≥ 7 │
                     ▼
           TelegramNotifier ──► Your Telegram
                     │
                 Database (SQLite) ── deduplication
```

---

## Sample Telegram Alert

```
🚀 Job Alert

🏢 Company: Shopify
💼 Role: Senior Backend Engineer
📍 Location: Remote, Canada
⭐ Match Score: 9/10

💡 Why it's a match:
Strong Python and distributed systems skills align perfectly with the role requirements.

🔗 Apply Here
```

---

## Troubleshooting

| Issue | Fix |
|---|---|
| `Missing required environment variable` | Ensure `.env` exists and all required keys are set. Copy `.env.example` to `.env` |
| `Resume not found` | Set correct `RESUME_PATH` in `.env` (absolute or relative path) |
| `Playwright timeout` | Increase `playwright_timeout` (default: 30000ms) in `.env` |
| `Telegram send error` | Verify bot token and chat ID are correct; send `/start` to your bot first |
| No jobs found | Add more companies to `companies.csv` or increase crawl interval |
| No job matches | Lower `MATCH_SCORE_THRESHOLD` (try 4-5 instead of 7) or expand your skills in resume |
| GitHub rate limit (60/hr) | Set `GITHUB_TOKEN` env var with a [personal access token](https://github.com/settings/tokens) |
| Unicode console errors | This is fixed in the latest version (Windows UTF-8 encoding) |

---

## Analyzing Your Profile

Want to see what the AI extracted from your resume + GitHub?

```bash
python analyze_profile.py
```

This shows:
- ✅ Extracted skills, technologies, roles
- ✅ Combined GitHub languages + frameworks
- ✅ All matched jobs with scores and reasons

---

## Viewing Scraped Jobs

Browse all jobs found by the scraper:

```bash
python view_jobs.py
```

Shows:
- All 174+ jobs by company
- Job titles, locations, descriptions
- Apply links

---

## Testing vs Production

### **Test Mode** (Quick Feedback)
```env
SCHEDULER_INTERVAL_HOURS=0.05    # Runs every 3 minutes
MATCH_SCORE_THRESHOLD=4           # Lower threshold to see matches
MAX_COMPANIES_PER_RUN=10          # Fewer companies for speed
```

### **Production Mode** (Real Job Hunting)
```env
SCHEDULER_INTERVAL_HOURS=6        # Runs every 6 hours
MATCH_SCORE_THRESHOLD=7           # Only high-quality matches
MAX_COMPANIES_PER_RUN=50          # Scan more companies
```

---

## Logs

All activity is logged to `logs/job_hunter_YYYYMMDD_HHMMSS.log`

View the latest run:
```bash
tail -f logs/job_hunter_*.log
```

---

## API Costs

- **Groq API**: Free tier — 30 requests/minute, unlimited monthly (generous!)
- **Telegram Bot**: Free
- **GitHub API**: Free (public repos, 60 req/hr unauthenticated)
- **Playwright**: Free (bundled)

**Total monthly cost: $0** ✅

---

## Security

- ✅ All secrets stored in `.env` (ignored by `.gitignore`)
- ✅ No credentials hardcoded in source
- ✅ Safe to push to GitHub
- ⚠️ Don't commit `.env` file with real API keys

Before sharing:
1. Regenerate your Groq API key
2. Revoke your Telegram bot token
3. Never push `.env` to GitHub

---

## License

MIT — free to use and modify.

---

## Examples

### Example 1: Add Company
Edit `companies.csv`:
```csv
Microsoft,https://microsoft.com,Canada
Amazon,https://amazon.jobs,USA
```

### Example 2: Adjust Matching Sensitivity
In `.env`:
```
MATCH_SCORE_THRESHOLD=5    # More matches (less strict)
MATCH_SCORE_THRESHOLD=9    # Fewer matches (very strict)
```

### Example 3: Scan More Companies Per Run
In `.env`:
```
MAX_COMPANIES_PER_RUN=50   # Scan up to 50 companies
```

---

## Contributing

Feel free to:
- Add more companies to `companies.csv`
- Improve job matching logic in `job_matcher.py`
- Add support for more job boards
- Create issues for bugs or feature requests

---

## Disclaimer

This tool is for educational purposes. Always follow job board terms of service and robots.txt. Be respectful of server resources when scraping.
