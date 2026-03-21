# MASTER PROMPT: AI Job Hunting Agent - Multi-Agent System Implementation

## CONTEXT & PROJECT OVERVIEW

I am building an **AI-powered job hunting agent** that autonomously finds, matches, and applies to jobs. The current system works but needs transformation into a **production-ready multi-agent platform** with advanced capabilities.

**Current System:**
- Python 3.11+ application
- SQLite database (needs migration to PostgreSQL)
- Groq LLM for job matching
- Playwright for web scraping
- Telegram notifications
- Single-threaded pipeline: Resume → Scrape → Match → Notify

**Goal:**
Transform into a **sophisticated multi-agent ecosystem** with:
- Specialized agents collaborating via orchestrator
- RAG (Retrieval-Augmented Generation) with vector database
- Multi-source job discovery (LinkedIn, Indeed, RemoteOK, etc.)
- Auto-application system
- Web dashboard (FastAPI + React)
- Interview preparation suite
- Real-time notifications (Telegram + Email + SMS)
- Production-grade infrastructure (Docker + PostgreSQL + Redis)

---

## ARCHITECTURAL PRINCIPLES

When generating code, always follow these principles:

### 1. Multi-Agent Architecture
```
AgentOrchestrator (Coordinator)
├── ProfileAnalysisAgent → Analyzes resume + GitHub + builds skill graph
├── MarketResearchAgent → Gathers salary data + skill demand trends
├── JobDiscoveryAgent → Scrapes jobs from multiple sources
├── MatchingAgent → Multi-dimensional job scoring with RAG
├── ApplicationAgent → Auto-applies to jobs with tailored resumes
├── InterviewPrepAgent → Generates interview Q&A + company research
├── NetworkingAgent → Analyzes LinkedIn connections for referrals
└── NotificationAgent → Multi-channel alerts (Telegram/Email/SMS)
```

**Key Requirements:**
- Each agent is **independent and reusable**
- Agents communicate via **shared context** and **message bus (Redis)**
- **Dependency management**: orchestrator runs agents in optimal order
- **Parallel execution**: independent agents run concurrently
- **Error isolation**: one agent failure doesn't crash the system
- **State persistence**: agent results stored in database

### 2. Base Agent Structure
Every agent must inherit from this base class:

```python
from typing import Dict, Any
import asyncio
from enum import Enum
from dataclasses import dataclass

class AgentStatus(Enum):
    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"

@dataclass
class AgentResult:
    agent_name: str
    status: AgentStatus
    data: Any
    error: str = None
    execution_time: float = 0.0

class BaseAgent:
    def __init__(self, name: str):
        self.name = name
        self.status = AgentStatus.IDLE
    
    async def execute(self, context: Dict[str, Any]) -> AgentResult:
        """Override this in subclasses"""
        raise NotImplementedError
```

### 3. Technology Stack

**Core Technologies:**
```python
# Always use these libraries:

# Async Operations
import asyncio
import aiohttp
import aiofiles

# LLM APIs
from groq import AsyncGroq  # Fast inference
from openai import AsyncOpenAI  # Advanced reasoning
from anthropic import AsyncAnthropic  # Claude for complex tasks

# Vector Database
import chromadb  # OR pinecone  # For RAG
from sentence_transformers import SentenceTransformer

# Database
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import declarative_base, sessionmaker

# Web Scraping
from playwright.async_api import async_playwright
from bs4 import BeautifulSoup

# Task Queue
import celery
from celery import Celery

# Caching & Message Bus
import redis.asyncio as redis

# API Framework
from fastapi import FastAPI, WebSocket
from pydantic import BaseModel, Field

# Configuration
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

# Monitoring
from prometheus_client import Counter, Histogram, Gauge
```

### 4. Project Structure
```
job_hunter/
├── agents/
│   ├── __init__.py
│   ├── orchestrator.py          # Main orchestrator
│   ├── base.py                  # BaseAgent class
│   ├── profile_agent.py         # Profile analysis
│   ├── market_agent.py          # Market research
│   ├── discovery_agent.py       # Job scraping
│   ├── matching_agent.py        # Job matching
│   ├── application_agent.py     # Auto-apply
│   ├── interview_agent.py       # Interview prep
│   └── notification_agent.py    # Alerts
│
├── rag/
│   ├── __init__.py
│   ├── vector_store.py          # Vector DB wrapper
│   ├── knowledge_builder.py     # Knowledge base population
│   └── retriever.py             # Semantic search
│
├── database/
│   ├── __init__.py
│   ├── models.py                # SQLAlchemy models
│   ├── connection.py            # DB connection pool
│   └── migrations/              # Alembic migrations
│
├── scrapers/
│   ├── __init__.py
│   ├── base_scraper.py          # Base scraper class
│   ├── linkedin_scraper.py
│   ├── indeed_scraper.py
│   ├── remoteok_scraper.py
│   └── company_scraper.py
│
├── api/
│   ├── __init__.py
│   ├── main.py                  # FastAPI app
│   ├── routes/
│   │   ├── jobs.py
│   │   ├── profile.py
│   │   └── analytics.py
│   └── websocket.py             # Real-time updates
│
├── config.py                    # Pydantic settings
├── utils.py                     # Helper functions
└── main.py                      # Entry point
```

---

## IMPLEMENTATION GUIDELINES

### DATABASE SCHEMA (PostgreSQL)

Always use this schema:

```sql
-- Users and Profiles
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    github_username VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE user_profiles (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    resume_text TEXT,
    skills JSONB,
    experience_years INTEGER,
    preferred_roles JSONB,
    locations JSONB,
    salary_min INTEGER,
    salary_max INTEGER,
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Companies and Jobs
CREATE TABLE companies (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    website VARCHAR(500),
    careers_url VARCHAR(500),
    industry VARCHAR(255),
    last_scraped TIMESTAMP
);

CREATE TABLE jobs (
    id SERIAL PRIMARY KEY,
    company_id INTEGER REFERENCES companies(id),
    title VARCHAR(500) NOT NULL,
    description TEXT,
    location VARCHAR(255),
    salary_min INTEGER,
    salary_max INTEGER,
    posted_date DATE,
    source VARCHAR(100),
    url VARCHAR(1000) UNIQUE,
    requirements JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Job Matching
CREATE TABLE job_matches (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    job_id INTEGER REFERENCES jobs(id),
    match_score DECIMAL(4,2),
    skill_match DECIMAL(4,2),
    experience_fit DECIMAL(4,2),
    compensation_score DECIMAL(4,2),
    reasoning TEXT,
    notified BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(user_id, job_id)
);

-- Applications
CREATE TABLE applications (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    job_id INTEGER REFERENCES jobs(id),
    status VARCHAR(50),
    applied_date DATE,
    resume_version TEXT,
    notes TEXT,
    last_updated TIMESTAMP DEFAULT NOW()
);

-- Agent Runs
CREATE TABLE agent_runs (
    id SERIAL PRIMARY KEY,
    run_id VARCHAR(100) UNIQUE,
    user_id INTEGER REFERENCES users(id),
    agents_executed JSONB,
    jobs_found INTEGER,
    jobs_matched INTEGER,
    status VARCHAR(50),
    started_at TIMESTAMP,
    completed_at TIMESTAMP
);

-- Indexes
CREATE INDEX idx_jobs_company ON jobs(company_id);
CREATE INDEX idx_jobs_posted_date ON jobs(posted_date DESC);
CREATE INDEX idx_matches_score ON job_matches(match_score DESC);
```

### AGENT ORCHESTRATOR IMPLEMENTATION

Always implement orchestrator with these features:

```python
class AgentOrchestrator:
    """
    Required Features:
    1. Dependency graph resolution (topological sort)
    2. Parallel execution of independent agents
    3. Shared context management
    4. Error handling with retries
    5. Timeout management per agent
    6. Result persistence to database
    """
    
    def __init__(self):
        self.agents: Dict[str, BaseAgent] = {}
        self.execution_graph: Dict[str, List[str]] = {}
        self.shared_context: Dict[str, Any] = {}
        self.message_bus: MessageBus = None  # Redis-based
    
    def register_agent(self, agent: BaseAgent, dependencies: List[str] = None):
        """Register agent with its dependencies"""
        pass
    
    async def run_pipeline(self, initial_context: Dict = None) -> Dict[str, AgentResult]:
        """
        Execute agents in optimal order:
        1. Build execution plan (batches)
        2. Execute each batch in parallel
        3. Pass results to dependent agents
        4. Handle failures gracefully
        """
        pass
```

### LLM PROMPTING PATTERNS

When generating LLM prompts, always use these patterns:

#### 1. Structured Output with JSON
```python
prompt = f"""Analyze this job and return ONLY valid JSON:

Job: {job}
Profile: {profile}

Return:
{{
  "match_score": 8.5,
  "skill_match": 9.0,
  "experience_fit": 8.0,
  "reasoning": "Strong technical alignment...",
  "recommendation": "apply"
}}
"""

response = await llm.create(
    model="mixtral-8x7b-32768",
    messages=[{"role": "user", "content": prompt}],
    temperature=0.1,
    response_format={"type": "json_object"}
)
```

#### 2. Multi-Dimensional Analysis
```python
prompt = f"""Score this job on multiple dimensions (1-10 scale):

Job: {job}
Candidate: {profile}

Dimensions:
1. skill_match - Technical skills alignment
2. experience_fit - Experience level match
3. growth_potential - Career advancement
4. compensation - Salary vs expectations
5. culture_fit - Company culture alignment
6. location_score - Location preference
7. company_reputation - Stability/rating

For each dimension:
- Score (1-10)
- Reasoning (1-2 sentences)
- Evidence from job description

Return as JSON with all dimensions.
"""
```

#### 3. RAG-Enhanced Prompts
```python
# Always retrieve context first
relevant_docs = await vector_store.search(
    query=f"{job['title']} {job['company']}",
    n_results=5
)

prompt = f"""Use this context from successful past applications:

CONTEXT:
{relevant_docs}

CURRENT JOB:
{job}

CANDIDATE:
{profile}

Based on similar successful applications, analyze this match and provide:
1. Success probability (0-100%)
2. Key strengths
3. Potential concerns
4. Application strategy
"""
```

### RAG IMPLEMENTATION

Always implement RAG with:

```python
class VectorKnowledgeBase:
    """
    Required Collections:
    - jobs: All job postings with embeddings
    - companies: Company data and culture info
    - interview_questions: Q&A bank by role/company
    - successful_applications: Past successes for learning
    - salary_data: Compensation benchmarks
    """
    
    def __init__(self):
        self.client = chromadb.Client()
        self.encoder = SentenceTransformer('all-MiniLM-L6-v2')
    
    async def add_document(self, collection: str, doc: Dict):
        """Add document with embedding"""
        text = self._create_text_representation(doc)
        embedding = self.encoder.encode(text).tolist()
        # Add to collection
    
    async def semantic_search(self, query: str, collection: str, n_results: int = 5):
        """Search with semantic similarity"""
        query_embedding = self.encoder.encode(query).tolist()
        # Return similar documents
```

### WEB SCRAPING PATTERNS

Always implement scrapers with:

```python
class BaseScraper:
    """
    Required Features:
    1. Retry logic (3 attempts with exponential backoff)
    2. Rate limiting (respect robots.txt)
    3. Rotating user agents
    4. Error handling and logging
    5. Data validation with Pydantic
    6. Deduplication
    """
    
    async def scrape(self, url: str) -> List[Dict]:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            
            # Set user agent
            await page.set_extra_http_headers({
                "User-Agent": self._random_user_agent()
            })
            
            try:
                await page.goto(url, timeout=60000)
                await page.wait_for_selector(self.job_card_selector)
                
                # Extract data
                jobs = await self._extract_jobs(page)
                
                return jobs
            except Exception as e:
                logger.error(f"Scraping failed: {e}")
                return []
            finally:
                await browser.close()
```

### AUTO-APPLICATION SYSTEM

Implement with platform detection:

```python
class ApplicationAgent(BaseAgent):
    """
    Required Platforms:
    - LinkedIn Easy Apply
    - Indeed Quick Apply
    - Greenhouse ATS
    - Lever ATS
    - Generic form filling
    """
    
    async def auto_apply(self, job: Dict, profile: Dict):
        # 1. Detect platform
        platform = self._detect_platform(job['url'])
        
        # 2. Generate tailored resume (ATS-optimized)
        resume = await self._tailor_resume(job, profile)
        
        # 3. Generate cover letter
        cover_letter = await self._generate_cover_letter(job, profile)
        
        # 4. Apply based on platform
        if platform == 'linkedin':
            result = await self._apply_linkedin(job, resume, cover_letter)
        elif platform == 'indeed':
            result = await self._apply_indeed(job, resume, cover_letter)
        else:
            result = await self._apply_generic(job, resume, cover_letter)
        
        # 5. Track application in database
        await self._save_application(result)
        
        return result
```

### ERROR HANDLING

Always use this pattern:

```python
from tenacity import retry, stop_after_attempt, wait_exponential
import logging

logger = logging.getLogger(__name__)

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10)
)
async def resilient_operation():
    try:
        # Your operation
        result = await some_async_operation()
        return result
    except SpecificException as e:
        logger.error(f"Operation failed: {e}")
        raise  # Let retry handle it
    except Exception as e:
        logger.critical(f"Unexpected error: {e}")
        # Maybe don't retry on unexpected errors
        return None
```

### CONFIGURATION MANAGEMENT

Always use Pydantic Settings:

```python
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    # Database
    database_url: str = "postgresql+asyncpg://user:pass@localhost/jobhunter"
    
    # Redis
    redis_url: str = "redis://localhost:6379"
    
    # LLM APIs
    groq_api_key: str
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    
    # Models
    profile_model: str = "mixtral-8x7b-32768"
    matching_model: str = "mixtral-8x7b-32768"
    
    # Scraping
    playwright_timeout: int = 60000
    max_concurrent_scrapers: int = 5
    
    # Matching
    match_score_threshold: float = 7.0
    
    # Notifications
    telegram_token: str
    telegram_chat_id: str
    
    # Feature Flags
    enable_auto_apply: bool = False
    enable_rag: bool = True
    
    class Config:
        env_file = ".env"

settings = Settings()
```

---

## IMPLEMENTATION PRIORITIES

When I ask you to implement features, follow this priority order:

### Phase 1: Foundation (Week 1-2)
1. **PostgreSQL Migration**
   - Create SQLAlchemy models
   - Set up async connection pool
   - Migrate data from SQLite

2. **Docker Setup**
   - Dockerfile for application
   - docker-compose.yml with PostgreSQL + Redis
   - Development environment

3. **Base Agent Framework**
   - BaseAgent class
   - AgentOrchestrator with dependency resolution
   - Shared context management

### Phase 2: Core Agents (Week 3-6)
1. **ProfileAnalysisAgent**
   - Enhanced resume parsing
   - GitHub integration
   - Skill graph generation

2. **JobDiscoveryAgent**
   - LinkedIn scraper
   - Indeed scraper
   - RemoteOK scraper
   - Company career pages

3. **MatchingAgent**
   - Multi-dimensional scoring
   - LLM-powered reasoning
   - Batch processing

4. **NotificationAgent**
   - Telegram (existing)
   - Email support
   - SMS support (optional)

### Phase 3: Advanced Features (Week 7-10)
1. **RAG System**
   - Vector database setup (Chroma)
   - Knowledge base builder
   - Semantic search integration

2. **Auto-Application**
   - LinkedIn Easy Apply automation
   - Resume tailoring per job
   - Cover letter generation

3. **Web Dashboard**
   - FastAPI backend
   - React frontend
   - WebSocket for real-time updates

### Phase 4: Production (Week 11-13)
1. **Testing**
   - Unit tests (pytest)
   - Integration tests
   - Load testing

2. **Monitoring**
   - Prometheus metrics
   - Grafana dashboards
   - Error tracking (Sentry)

3. **Deployment**
   - Kubernetes manifests
   - CI/CD pipeline
   - Production configuration

---

## CODE GENERATION RULES

When generating code:

1. **Always use type hints** (Python 3.11+ syntax)
   ```python
   async def process_jobs(jobs: List[Dict[str, Any]]) -> List[JobMatch]:
       ...
   ```

2. **Always use async/await** for I/O operations
   ```python
   async def fetch_data():
       async with aiohttp.ClientSession() as session:
           async with session.get(url) as response:
               return await response.json()
   ```

3. **Always use Pydantic models** for data validation
   ```python
   from pydantic import BaseModel, Field
   
   class JobPosting(BaseModel):
       title: str
       company: str
       location: Optional[str] = None
       salary_min: Optional[int] = Field(None, ge=0)
   ```

4. **Always add logging**
   ```python
   import logging
   logger = logging.getLogger(__name__)
   
   logger.info("Starting operation")
   logger.error(f"Operation failed: {error}")
   ```

5. **Always handle errors gracefully**
   ```python
   try:
       result = await operation()
   except SpecificError as e:
       logger.error(f"Expected error: {e}")
       return default_value
   except Exception as e:
       logger.critical(f"Unexpected error: {e}")
       raise
   ```

6. **Always add docstrings**
   ```python
   async def analyze_profile(resume_path: str) -> ProfileData:
       """
       Analyze resume and build comprehensive user profile.
       
       Args:
           resume_path: Path to PDF resume file
           
       Returns:
           ProfileData: Structured profile with skills, experience, etc.
           
       Raises:
           FileNotFoundError: If resume file doesn't exist
           ValueError: If resume cannot be parsed
       """
       pass
   ```

7. **Always use environment variables** for secrets
   ```python
   # NEVER hardcode API keys
   api_key = os.getenv("GROQ_API_KEY")  # ❌ Bad
   api_key = settings.groq_api_key      # ✅ Good
   ```

8. **Always validate data** before database operations
   ```python
   job = JobPosting(**raw_data)  # Validates with Pydantic
   await db.session.add(job)
   ```

---

## TESTING REQUIREMENTS

Always generate tests with:

```python
import pytest
from unittest.mock import AsyncMock, patch

@pytest.mark.asyncio
async def test_agent_execution():
    """Test agent executes successfully"""
    agent = MyAgent(config)
    context = {"user_id": 1}
    
    result = await agent.execute(context)
    
    assert result.status == AgentStatus.COMPLETED
    assert result.data is not None

@pytest.mark.asyncio
async def test_agent_error_handling():
    """Test agent handles errors gracefully"""
    agent = MyAgent(config)
    
    with patch('some_module.function', side_effect=Exception("Test error")):
        result = await agent.execute({})
        
        assert result.status == AgentStatus.FAILED
        assert "Test error" in result.error
```

---

## DOCKER CONFIGURATION

Always use this docker-compose structure:

```yaml
version: '3.8'

services:
  postgres:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: jobhunter
      POSTGRES_PASSWORD: ${DB_PASSWORD}
      POSTGRES_DB: jobhunter
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
  
  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
  
  app:
    build: .
    depends_on:
      - postgres
      - redis
    environment:
      - DATABASE_URL=postgresql+asyncpg://jobhunter:${DB_PASSWORD}@postgres/jobhunter
      - REDIS_URL=redis://redis:6379
      - GROQ_API_KEY=${GROQ_API_KEY}
    volumes:
      - .:/app
      - ./logs:/app/logs
    command: python -m job_hunter.main

volumes:
  postgres_data:
  redis_data:
```

---

## FASTAPI WEB DASHBOARD

Always structure API with:

```python
from fastapi import FastAPI, WebSocket, Depends
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Job Hunter API", version="2.0.0")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routes
@app.get("/api/jobs/matches")
async def get_matches(
    user_id: int,
    min_score: float = 7.0,
    db: AsyncSession = Depends(get_db)
):
    """Get job matches for user"""
    query = select(JobMatch).where(
        JobMatch.user_id == user_id,
        JobMatch.match_score >= min_score
    ).order_by(JobMatch.match_score.desc())
    
    result = await db.execute(query)
    return result.scalars().all()

# WebSocket for real-time updates
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            # Send new matches in real-time
            await websocket.send_json({
                "type": "new_match",
                "data": {...}
            })
    except WebSocketDisconnect:
        pass
```

---

## MONITORING & OBSERVABILITY

Always add metrics:

```python
from prometheus_client import Counter, Histogram, Gauge

# Define metrics
jobs_scraped = Counter('jobs_scraped_total', 'Total jobs scraped', ['source'])
match_score_dist = Histogram('match_score', 'Match score distribution')
agent_duration = Histogram('agent_duration_seconds', 'Agent execution time', ['agent_name'])

# Use metrics
jobs_scraped.labels(source='linkedin').inc()
match_score_dist.observe(8.5)

with agent_duration.labels(agent_name='ProfileAnalysis').time():
    await agent.execute()
```

---

## EXAMPLE: COMPLETE AGENT IMPLEMENTATION

When I ask for an agent, generate complete code like this:

```python
# job_hunter/agents/profile_agent.py

from typing import Dict, Any, List
from groq import AsyncGroq
import pdfplumber
import aiohttp
from .base import BaseAgent, AgentResult, AgentStatus
import logging

logger = logging.getLogger(__name__)

class ProfileAnalysisAgent(BaseAgent):
    """
    Analyzes user resume and GitHub profile to build comprehensive profile.
    
    Features:
    - PDF resume parsing
    - GitHub API integration
    - LLM-powered skill extraction
    - Career trajectory analysis
    - Skill graph generation
    """
    
    def __init__(self, config):
        super().__init__("ProfileAnalysis")
        self.groq = AsyncGroq(api_key=config.groq_api_key)
        self.github_token = config.github_token
        self.resume_path = config.resume_path
        
    async def execute(self, context: Dict[str, Any]) -> AgentResult:
        """
        Build user profile from resume and GitHub.
        
        Args:
            context: Must contain 'github_username'
            
        Returns:
            AgentResult with profile data
        """
        try:
            logger.info("Starting profile analysis")
            
            # Extract resume data
            resume_data = await self._analyze_resume()
            
            # Get GitHub data
            github_username = context.get("github_username")
            github_data = await self._analyze_github(github_username)
            
            # Synthesize profile
            profile = await self._synthesize_profile(resume_data, github_data)
            
            logger.info("Profile analysis completed")
            
            return AgentResult(
                agent_name=self.name,
                status=AgentStatus.COMPLETED,
                data=profile
            )
            
        except Exception as e:
            logger.error(f"Profile analysis failed: {e}")
            return AgentResult(
                agent_name=self.name,
                status=AgentStatus.FAILED,
                data=None,
                error=str(e)
            )
    
    async def _analyze_resume(self) -> Dict[str, Any]:
        """Extract structured data from PDF resume"""
        
        with pdfplumber.open(self.resume_path) as pdf:
            text = "\n".join([page.extract_text() for page in pdf.pages])
        
        prompt = f"""Analyze this resume and extract structured information:

Resume:
{text}

Extract and return ONLY valid JSON:
{{
  "skills": {{
    "technical": ["Python", "AWS", ...],
    "soft": ["Leadership", "Communication"],
    "languages": ["English", "Spanish"],
    "frameworks": ["React", "Django"]
  }},
  "experience": [
    {{
      "role": "Senior Engineer",
      "company": "Acme Corp",
      "duration_months": 24,
      "achievements": ["Led team of 5", "Increased performance 40%"]
    }}
  ],
  "education": [...],
  "certifications": [...],
  "career_level": "senior",
  "preferred_roles": ["Staff Engineer", "Engineering Manager"],
  "locations": ["San Francisco", "Remote"]
}}
"""

        response = await self.groq.chat.completions.create(
            model="mixtral-8x7b-32768",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            response_format={"type": "json_object"}
        )
        
        return json.loads(response.choices[0].message.content)
    
    async def _analyze_github(self, username: str) -> Dict[str, Any]:
        """Fetch and analyze GitHub profile"""
        
        headers = {}
        if self.github_token:
            headers["Authorization"] = f"token {self.github_token}"
        
        async with aiohttp.ClientSession(headers=headers) as session:
            # Get user data
            async with session.get(f"https://api.github.com/users/{username}") as resp:
                user_data = await resp.json()
            
            # Get repositories
            async with session.get(
                f"https://api.github.com/users/{username}/repos?sort=updated&per_page=10"
            ) as resp:
                repos = await resp.json()
        
        # Aggregate languages and topics
        languages = {}
        topics = set()
        
        for repo in repos:
            if repo.get("language"):
                languages[repo["language"]] = languages.get(repo["language"], 0) + 1
            topics.update(repo.get("topics", []))
        
        return {
            "languages": languages,
            "topics": list(topics),
            "top_repos": repos[:5],
            "total_stars": sum(r.get("stargazers_count", 0) for r in repos)
        }
    
    async def _synthesize_profile(
        self,
        resume: Dict,
        github: Dict
    ) -> Dict[str, Any]:
        """Merge resume and GitHub into unified profile"""
        
        prompt = f"""Create a unified professional profile:

Resume Data:
{json.dumps(resume, indent=2)}

GitHub Data:
{json.dumps(github, indent=2)}

Return ONLY valid JSON with:
{{
  "core_skills": ["Python", "AWS", ...],
  "technology_stack": {{
    "primary": ["Python", "React"],
    "secondary": ["Docker", "PostgreSQL"]
  }},
  "experience_level": "senior",
  "specializations": ["Backend Development", "System Design"],
  "career_goals": ["Staff Engineer", "Tech Lead"],
  "strengths": ["Strong Python skills", "Cloud expertise"],
  "learning_interests": ["Kubernetes", "Machine Learning"]
}}
"""

        response = await self.groq.chat.completions.create(
            model="mixtral-8x7b-32768",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            response_format={"type": "json_object"}
        )
        
        synthesized = json.loads(response.choices[0].message.content)
        
        # Merge with original data
        synthesized["resume_data"] = resume
        synthesized["github_data"] = github
        
        return synthesized
```

---

## USAGE INSTRUCTIONS

**How to use this master prompt:**

1. **Copy this entire prompt** into your IDE (Cursor, GitHub Copilot, Windsurf, etc.)

2. **Save as a project file** (e.g., `MASTER_PROMPT.md` in your repo root)

3. **Reference it when asking questions:**
   ```
   @MASTER_PROMPT.md Implement the ProfileAnalysisAgent with all features
   @MASTER_PROMPT.md Create the database models for PostgreSQL
   @MASTER_PROMPT.md Build the FastAPI backend with WebSocket support
   @MASTER_PROMPT.md Implement the RAG system with Chroma
   ```

4. **Ask for specific components:**
   ```
   Following MASTER_PROMPT.md, create:
   - AgentOrchestrator class
   - LinkedIn scraper
   - Auto-application system
   - Web dashboard API routes
   ```

5. **Request refactoring:**
   ```
   Refactor my existing code to match MASTER_PROMPT.md architecture:
   - Migrate to PostgreSQL
   - Add multi-agent orchestration
   - Implement async patterns
   ```

---

## QUICK START COMMANDS

When implementing, ask AI assistant:

1. **Phase 1: Foundation**
   ```
   @MASTER_PROMPT.md Create PostgreSQL schema and SQLAlchemy models
   @MASTER_PROMPT.md Implement BaseAgent class and AgentOrchestrator
   @MASTER_PROMPT.md Set up Docker Compose with PostgreSQL + Redis
   ```

2. **Phase 2: Core Agents**
   ```
   @MASTER_PROMPT.md Implement ProfileAnalysisAgent
   @MASTER_PROMPT.md Implement JobDiscoveryAgent with LinkedIn scraper
   @MASTER_PROMPT.md Implement MatchingAgent with multi-dimensional scoring
   ```

3. **Phase 3: Advanced Features**
   ```
   @MASTER_PROMPT.md Set up RAG system with ChromaDB
   @MASTER_PROMPT.md Implement auto-application system
   @MASTER_PROMPT.md Build FastAPI backend with WebSocket
   ```

4. **Phase 4: Testing & Deployment**
   ```
   @MASTER_PROMPT.md Generate pytest tests for all agents
   @MASTER_PROMPT.md Create Kubernetes deployment manifests
   @MASTER_PROMPT.md Add Prometheus metrics
   ```

---

## FINAL NOTES

- **Always follow async patterns** - Use `async/await` everywhere
- **Always use type hints** - Makes code self-documenting
- **Always add error handling** - Graceful degradation
- **Always log important events** - Debugging and monitoring
- **Always validate data** - Pydantic models
- **Always write tests** - Pytest with async support
- **Always use environment variables** - Never hardcode secrets
- **Always add docstrings** - Explain complex logic

When generating code, prioritize:
1. **Correctness** - Code must work
2. **Completeness** - Include all necessary imports, error handling
3. **Best practices** - Follow Python conventions
4. **Production-ready** - Real error handling, logging, monitoring

---

**THIS MASTER PROMPT WILL GUIDE THE AI TO GENERATE COMPLETE, PRODUCTION-READY CODE THAT FOLLOWS BEST PRACTICES AND IMPLEMENTS THE MULTI-AGENT ARCHITECTURE.**