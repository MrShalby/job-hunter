"""
app.py
------
Flask dashboard to visualize job hunting platform metrics and applications.
"""

import sys
from pathlib import Path
import os

# Add parent directory to sys.path to allow imports from job_hunter
parent_dir = str(Path(__file__).parent.parent)
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

from flask import Flask, render_template, jsonify
from database import Database
from config import load_config

app = Flask(__name__)
cfg = load_config()
db = Database(cfg.db_path)

@app.route("/")
def index():
    stats = db.stats()
    return render_template("index.html", stats=stats)

@app.route("/api/stats")
def get_stats():
    return jsonify(db.stats())

@app.route("/api/applications")
def get_applications():
    with db._connect() as conn:
        rows = conn.execute(
            "SELECT a.status, a.updated_at, j.title, c.name "
            "FROM applications a "
            "JOIN jobs j ON j.id=a.job_id "
            "JOIN companies c ON c.id=j.company_id "
            "ORDER BY a.updated_at DESC"
        ).fetchall()
        return jsonify([dict(r) for r in rows])

@app.route("/api/skill-gaps")
def get_skill_gaps():
    with db._connect() as conn:
        rows = conn.execute(
            "SELECT skill, frequency FROM skill_gaps ORDER BY frequency DESC LIMIT 8"
        ).fetchall()
        return jsonify([dict(r) for r in rows])

@app.route("/api/recent-matches")
def get_recent_matches():
    with db._connect() as conn:
        rows = conn.execute(
            "SELECT mj.match_score, mj.match_reason, j.title, c.name, j.location, j.apply_link, mj.matched_at "
            "FROM matched_jobs mj "
            "JOIN jobs j ON j.id=mj.job_id "
            "JOIN companies c ON c.id=j.company_id "
            "ORDER BY mj.matched_at DESC LIMIT 10"
        ).fetchall()
        return jsonify([dict(r) for r in rows])

@app.route("/api/scraper-logs")
def get_scraper_logs():
    with db._connect() as conn:
        rows = conn.execute(
            "SELECT url, status, error_message, duration_ms, created_at "
            "FROM scraper_logs ORDER BY created_at DESC LIMIT 15"
        ).fetchall()
        return jsonify([dict(r) for r in rows])

@app.route("/api/analytics/scores")
def get_score_distribution():
    with db._connect() as conn:
        rows = conn.execute(
            "SELECT CAST(match_score AS INT) as score_bucket, COUNT(*) as count "
            "FROM matched_jobs GROUP BY score_bucket"
        ).fetchall()
        return jsonify([dict(r) for r in rows])

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=cfg.dashboard_port, debug=True)
