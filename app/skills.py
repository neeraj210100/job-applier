"""Canonical skill catalogue + extraction.

Matching on a curated vocabulary is far more explainable (and far less noisy) than
raw keyword overlap: "React" in a job description and "React.js" on a resume become
the same skill, while "Java" never matches "JavaScript".
"""

from __future__ import annotations

import re
from functools import lru_cache

from .textutil import title_case_skill

# key -> aliases as they appear in resumes / job posts
SKILL_ALIASES: dict[str, list[str]] = {
    # Languages
    "python": ["python"],
    "javascript": ["javascript", "java script", "js"],
    "typescript": ["typescript", "type script", "ts"],
    "java": ["java"],
    "kotlin": ["kotlin"],
    "golang": ["golang", "go lang"],
    "rust": ["rust"],
    "c++": ["c++", "cpp"],
    "c#": ["c#", "c sharp"],
    "php": ["php"],
    "ruby": ["ruby"],
    "scala": ["scala"],
    "swift": ["swift"],
    "sql": ["sql"],
    "bash": ["bash", "shell scripting", "shell script"],
    # Web / frontend
    "html": ["html", "html5"],
    "css": ["css", "css3"],
    "react": ["react", "react.js", "reactjs"],
    "next.js": ["next.js", "nextjs", "next js"],
    "vue": ["vue", "vue.js", "vuejs"],
    "angular": ["angular", "angularjs"],
    "node.js": ["node.js", "nodejs", "node js"],
    "express": ["express.js", "expressjs"],
    "tailwind": ["tailwind", "tailwind css", "tailwindcss"],
    "redux": ["redux", "redux toolkit"],
    "webpack": ["webpack"],
    "accessibility": ["accessibility", "wcag", "a11y"],
    "ui/ux": ["ui/ux", "ui ux", "user interface design"],
    "figma": ["figma"],
    "user research": ["user research", "usability testing", "user interviews"],
    "product design": ["product design", "interaction design", "visual design"],
    "prototyping": ["prototyping", "wireframing", "wireframes"],
    "design systems": ["design system", "design systems"],
    # Backend / architecture
    "rest api": ["rest api", "restful api", "restful services", "rest apis", "restful"],
    "graphql": ["graphql"],
    "grpc": ["grpc"],
    "microservices": ["microservices", "microservice"],
    "system design": ["system design", "distributed systems", "distributed system"],
    "api": ["api", "apis", "api design"],
    "fastapi": ["fastapi"],
    "django": ["django"],
    "flask": ["flask"],
    "spring": ["spring framework", "spring mvc"],
    "spring boot": ["spring boot", "springboot"],
    "ruby on rails": ["ruby on rails", "rails"],
    "laravel": ["laravel"],
    "asp.net": ["asp.net", "asp net"],
    ".net": [".net", "dotnet", "dot net"],
    "websockets": ["websockets", "web sockets"],
    "message queue": ["message queue", "message queues", "rabbitmq", "sqs"],
    "kafka": ["kafka", "apache kafka"],
    "event-driven": ["event-driven", "event driven"],
    "oauth": ["oauth", "oauth2", "openid connect"],
    # Data
    "postgresql": ["postgresql", "postgres"],
    "mysql": ["mysql", "mariadb"],
    "mongodb": ["mongodb", "mongo"],
    "redis": ["redis"],
    "elasticsearch": ["elasticsearch", "opensearch"],
    "dynamodb": ["dynamodb"],
    "snowflake": ["snowflake"],
    "databricks": ["databricks"],
    "data modeling": ["data modeling", "data modelling", "dimensional modeling"],
    "etl": ["etl", "elt", "data pipelines", "data pipeline"],
    "airflow": ["airflow", "apache airflow"],
    "dbt": ["dbt"],
    "spark": ["spark", "pyspark", "apache spark"],
    "hadoop": ["hadoop"],
    "data analysis": ["data analysis", "data analytics", "analytics"],
    "data engineering": ["data engineering", "data engineer"],
    "data visualization": ["data visualization", "data visualisation", "dashboards"],
    "pandas": ["pandas"],
    "numpy": ["numpy"],
    "excel": ["excel", "spreadsheets", "google sheets"],
    "tableau": ["tableau"],
    "power bi": ["power bi", "powerbi"],
    "looker": ["looker"],
    "statistics": ["statistics", "statistical analysis", "statistical modeling", "hypothesis testing"],
    "a/b testing": ["a/b testing", "ab testing", "experimentation"],
    # ML / AI
    "machine learning": ["machine learning", "ml models", "ml model"],
    "deep learning": ["deep learning", "neural networks", "neural network"],
    "nlp": ["nlp", "natural language processing"],
    "computer vision": ["computer vision"],
    "llm": ["llm", "llms", "large language models", "large language model", "generative ai", "genai"],
    "rag": ["rag", "retrieval augmented generation", "retrieval-augmented generation"],
    "pytorch": ["pytorch"],
    "tensorflow": ["tensorflow"],
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"],
    "mlops": ["mlops", "ml pipelines", "model deployment"],
    "recommendation systems": ["recommendation system", "recommendation systems", "recommender systems"],
    # Cloud / DevOps / security
    "aws": ["aws", "amazon web services"],
    "gcp": ["gcp", "google cloud", "google cloud platform"],
    "azure": ["azure", "microsoft azure"],
    "docker": ["docker", "containerization", "containers"],
    "kubernetes": ["kubernetes", "k8s", "eks", "aks", "gke"],
    "terraform": ["terraform", "infrastructure as code", "iac"],
    "ci/cd": ["ci/cd", "cicd", "continuous integration", "continuous delivery", "continuous deployment"],
    "jenkins": ["jenkins"],
    "github actions": ["github actions"],
    "gitlab ci": ["gitlab ci", "gitlab-ci"],
    "linux": ["linux", "unix"],
    "git": ["git", "github", "gitlab", "bitbucket"],
    "monitoring": ["monitoring", "observability", "prometheus", "grafana", "datadog"],
    "nginx": ["nginx"],
    "serverless": ["serverless", "lambda", "cloud functions"],
    "devops": ["devops", "site reliability", "sre"],
    "networking": ["networking", "tcp/ip", "dns"],
    "cybersecurity": ["cybersecurity", "information security", "infosec", "application security", "security"],
    "penetration testing": ["penetration testing", "pen testing", "ethical hacking"],
    "incident response": ["incident response", "security operations", "soc"],
    # QA
    "testing": ["testing", "unit tests", "integration tests", "test automation", "automated tests", "automated testing", "test coverage"],
    "selenium": ["selenium"],
    "playwright": ["playwright", "cypress"],
    "manual testing": ["manual testing", "qa testing", "quality assurance"],
    # Product / project / business
    "product management": ["product management", "product manager", "product strategy", "product roadmap"],
    "project management": ["project management", "project manager", "program management"],
    "agile": ["agile", "agile methodologies"],
    "scrum": ["scrum", "kanban"],
    "jira": ["jira", "confluence"],
    "stakeholder management": ["stakeholder management", "stakeholder communication", "stakeholders"],
    "requirements gathering": ["requirements gathering", "requirements analysis", "business analysis"],
    "roadmapping": ["roadmap", "roadmapping", "product roadmap"],
    "user stories": ["user stories", "user story", "acceptance criteria"],
    "go-to-market": ["go-to-market", "gtm", "go to market"],
    "salesforce": ["salesforce", "sfdc"],
    "hubspot": ["hubspot"],
    "crm": ["crm", "customer relationship management"],
    "sales": ["b2b sales", "enterprise sales", "saas sales", "sales pipeline"],
    "account management": ["account management", "key account"],
    "customer success": ["customer success", "customer onboarding", "customer retention"],
    "customer support": ["customer support", "customer service", "technical support"],
    "negotiation": ["negotiation", "contract negotiation"],
    "leadership": ["leadership", "team lead", "mentoring", "mentorship", "people management"],
    "communication": ["communication", "written communication", "verbal communication"],
    "problem solving": ["problem solving", "problem-solving", "analytical skills"],
    # Marketing / content
    "seo": ["seo", "search engine optimization", "search engine optimisation"],
    "sem": ["sem", "google ads", "ppc", "paid search"],
    "content marketing": ["content marketing", "content strategy", "copywriting"],
    "social media": ["social media", "social media marketing"],
    "email marketing": ["email marketing", "lifecycle marketing", "marketing automation"],
    "google analytics": ["google analytics", "ga4"],
    "brand": ["brand strategy", "branding"],
    "market research": ["market research", "competitive analysis"],
    # Finance / ops / HR
    "financial modeling": ["financial modeling", "financial modelling", "valuation"],
    "accounting": ["accounting", "bookkeeping", "gaap", "ifrs"],
    "financial analysis": ["financial analysis", "variance analysis", "fp&a"],
    "auditing": ["auditing", "audit"],
    "taxation": ["taxation", "tax compliance", "gst", "income tax"],
    "sap": ["sap"],
    "tally": ["tally", "tally erp"],
    "recruiting": ["recruiting", "talent acquisition", "sourcing", "technical recruiting"],
    "onboarding": ["employee onboarding", "onboarding programs"],
    "hr operations": ["hr operations", "human resources", "people operations"],
    "supply chain": ["supply chain", "logistics", "procurement"],
    "operations": ["operations management", "business operations", "process improvement"],
    # Healthcare / science
    "clinical research": ["clinical research", "clinical trials", "clinical trial"],
    "patient care": ["patient care", "patient safety"],
    "pharmacovigilance": ["pharmacovigilance", "drug safety"],
    "regulatory affairs": ["regulatory affairs", "regulatory compliance"],
    "medical writing": ["medical writing", "scientific writing"],
}

# Skills that only make sense as part of the list above; remove ambiguous duplicates
_CANONICAL: dict[str, str] = {}
for _key, _aliases in SKILL_ALIASES.items():
    for _alias in _aliases:
        _CANONICAL.setdefault(_alias.lower(), _key)

# Aliases that are too generic to scan for on their own (kept for UI/aliases only)
_SCAN_EXCLUDE = {"security", "analytics", "stakeholders", "roadmap", "api", "apis", "ts", "js", "restful"}


def _alias_pattern(alias: str) -> str:
    escaped = re.escape(alias.lower())
    # Allow flexible whitespace inside multi-word aliases
    escaped = escaped.replace(r"\ ", r"\s+")
    return r"(?<![a-z0-9])" + escaped + r"(?![a-z0-9])"


@lru_cache(maxsize=1)
def _compiled() -> list[tuple[str, re.Pattern[str]]]:
    patterns: list[tuple[str, re.Pattern[str]]] = []
    for key, aliases in SKILL_ALIASES.items():
        parts = []
        for alias in aliases:
            if alias.lower() in _SCAN_EXCLUDE:
                continue
            parts.append(_alias_pattern(alias))
        if not parts:
            parts = [_alias_pattern(a) for a in aliases]
        patterns.append((key, re.compile("|".join(parts), re.IGNORECASE)))
    return patterns


@lru_cache(maxsize=1)
def _canonical_patterns() -> list[tuple[str, re.Pattern[str]]]:
    """Patterns for normalising a single user-entered skill name."""
    out: list[tuple[str, re.Pattern[str]]] = []
    for key, aliases in SKILL_ALIASES.items():
        names = [key] + aliases
        out.append((key, re.compile(r"^(?:" + "|".join(re.escape(n).lower().replace(r"\ ", r"\s+") for n in names) + r")$", re.IGNORECASE)))
    return out


def extract_skills(text: str | None) -> dict[str, int]:
    """Return ``{canonical_skill: occurrence_count}`` found in ``text``."""
    if not text:
        return {}
    text = " ".join(text.replace("\u00a0", " ").split())
    found: dict[str, int] = {}
    for key, pattern in _compiled():
        count = len(pattern.findall(text))
        if count:
            found[key] = count
    return found


def canonicalize(skill: str) -> str | None:
    """Map a free-form skill label (from a profile) to its canonical key."""
    name = " ".join((skill or "").strip().lower().split())
    if not name:
        return None
    for key, pattern in _canonical_patterns():
        if pattern.match(name):
            return key
    return None


def label(key: str) -> str:
    return title_case_skill(key)


def labels(keys: list[str] | tuple[str, ...]) -> list[str]:
    return [label(k) for k in keys]


def known_skills() -> list[dict]:
    """Catalogue for the frontend skill picker."""
    return [{"key": k, "label": label(k)} for k in sorted(SKILL_ALIASES, key=label)]
