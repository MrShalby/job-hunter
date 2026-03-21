-- ============================================================
-- Migration 001: Initial Schema
-- AI Job Hunting Agent — Multi-Agent System
--
-- Target: PostgreSQL 15+
-- Run:    psql -U jobhunter -d jobhunter -f 001_initial_schema.sql
-- ============================================================

BEGIN;

-- ----------------------------------------------------------
-- 1. USERS
-- ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              SERIAL PRIMARY KEY,
    email           VARCHAR(255) UNIQUE NOT NULL,
    github_username VARCHAR(255),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ----------------------------------------------------------
-- 2. USER PROFILES
-- ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_profiles (
    id               SERIAL PRIMARY KEY,
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    resume_text      TEXT,
    skills           JSONB,
    experience_years INTEGER,
    preferred_roles  JSONB,
    locations        JSONB,
    salary_min       INTEGER,
    salary_max       INTEGER,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_profiles_user_id
    ON user_profiles(user_id);

CREATE INDEX IF NOT EXISTS idx_user_profiles_skills_gin
    ON user_profiles USING GIN (skills);

-- ----------------------------------------------------------
-- 3. COMPANIES
-- ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS companies (
    id           SERIAL PRIMARY KEY,
    name         VARCHAR(255) NOT NULL,
    website      VARCHAR(500),
    careers_url  VARCHAR(500),
    industry     VARCHAR(255),
    last_scraped TIMESTAMPTZ
);

-- ----------------------------------------------------------
-- 4. JOBS
-- ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS jobs (
    id           SERIAL PRIMARY KEY,
    company_id   INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    title        VARCHAR(500) NOT NULL,
    description  TEXT,
    location     VARCHAR(255),
    salary_min   INTEGER,
    salary_max   INTEGER,
    posted_date  DATE,
    source       VARCHAR(100),
    url          VARCHAR(1000) UNIQUE NOT NULL,
    requirements JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_jobs_company
    ON jobs(company_id);

CREATE INDEX IF NOT EXISTS idx_jobs_posted_date
    ON jobs(posted_date DESC);

CREATE INDEX IF NOT EXISTS idx_jobs_source
    ON jobs(source);

CREATE INDEX IF NOT EXISTS idx_jobs_requirements_gin
    ON jobs USING GIN (requirements);

-- ----------------------------------------------------------
-- 5. JOB MATCHES
-- ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS job_matches (
    id                 SERIAL PRIMARY KEY,
    user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_id             INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    match_score        NUMERIC(4,2) NOT NULL,
    skill_match        NUMERIC(4,2),
    experience_fit     NUMERIC(4,2),
    compensation_score NUMERIC(4,2),
    reasoning          TEXT,
    notified           BOOLEAN NOT NULL DEFAULT FALSE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_user_job UNIQUE (user_id, job_id)
);

CREATE INDEX IF NOT EXISTS idx_matches_score
    ON job_matches(match_score DESC);

CREATE INDEX IF NOT EXISTS idx_matches_user_id
    ON job_matches(user_id);

-- ----------------------------------------------------------
-- 6. APPLICATIONS
-- ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS applications (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_id          INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    status          VARCHAR(50),
    applied_date    DATE,
    resume_version  TEXT,
    cover_letter    TEXT,
    notes           TEXT,
    last_updated    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_applications_user_id
    ON applications(user_id);

CREATE INDEX IF NOT EXISTS idx_applications_status
    ON applications(status);

-- ----------------------------------------------------------
-- 7. AGENT RUNS
-- ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_runs (
    id               SERIAL PRIMARY KEY,
    run_id           VARCHAR(100) UNIQUE NOT NULL,
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    agents_executed  JSONB,
    jobs_found       INTEGER DEFAULT 0,
    jobs_matched     INTEGER DEFAULT 0,
    status           VARCHAR(50),
    started_at       TIMESTAMPTZ,
    completed_at     TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_user_id
    ON agent_runs(user_id);

CREATE INDEX IF NOT EXISTS idx_agent_runs_status
    ON agent_runs(status);

COMMIT;
