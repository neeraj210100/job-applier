"""Small text helpers shared by matching, tailoring and adapters."""

from __future__ import annotations

import html
import re
import unicodedata
from html.parser import HTMLParser

_WS_RE = re.compile(r"[ \t\r\f\v]+")
_MULTI_NL_RE = re.compile(r"\n{3,}")


class _TextExtractor(HTMLParser):
    _BLOCK = {
        "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
        "tr", "td", "th", "section", "article", "header", "footer", "blockquote", "pre",
    }
    _SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        tag = tag.lower()
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag == "li" and self._skip_depth == 0:
            self.parts.append("\n• ")
        elif tag in self._BLOCK and self._skip_depth == 0:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self._SKIP and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag in self._BLOCK and self._skip_depth == 0:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self.parts.append(data)

    def text(self) -> str:
        return "".join(self.parts)


def strip_html(raw: str | None) -> str:
    """Convert HTML (job descriptions, rich text) to readable plain text."""
    if not raw:
        return ""
    if "<" not in raw and "&" not in raw:
        return normalize_ws(raw)
    parser = _TextExtractor()
    try:
        parser.feed(raw)
        parser.close()
        out = parser.text()
    except Exception:  # pragma: no cover - malformed markup fallback
        out = re.sub(r"<[^>]+>", " ", raw)
    out = html.unescape(out)
    return normalize_ws(out)


def normalize_ws(text: str | None) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text).replace("\u00a0", " ").replace("\u200b", "")
    lines = [_WS_RE.sub(" ", line).strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out = "\n".join(lines)
    out = _MULTI_NL_RE.sub("\n\n", out)
    return out.strip()


def one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))].rstrip() + suffix


def slugify(text: str, fallback: str = "item") -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return slug[:60] or fallback


def safe_filename(name: str, fallback: str = "file") -> str:
    name = (name or "").replace("\\", "/").split("/")[-1]
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" ._") or fallback
    return stem[:120]


def html_escape(text: str | None) -> str:
    return html.escape(text or "", quote=True)


# ---------------------------------------------------------------------------
# Keyword helpers
# ---------------------------------------------------------------------------

STOPWORDS: frozenset[str] = frozenset(
    """
    a about above after again against all also am an and any are as at be because been before being below
    between both but by can cannot could did do does doing down during each few for from further had has have
    having he her here hers herself him himself his how i if in into is it its itself just me more most my
    myself no nor not now of off on once only or other our ours ourselves out over own same she should so some
    such than that the their theirs them themselves then there these they this those through to too under until
    up very was we were what when where which while who whom why will with would you your yours yourself
    yourselves etc via per within across among along around
    job role position candidate candidates applicant applicants company companies team teams work working works
    experience experienced years year looking seeking join joining help helping ability able strong excellent
    great good new including include includes required require requirements requirement preferred plus using use
    used will you'll we're we'll our you your opportunity opportunities career careers apply application
    responsibilities responsibility qualifications skills skill knowledge understanding familiarity
    benefits salary equal employer diversity inclusive offer offers etc
    """.split()
)


def tokenize(text: str | None) -> list[str]:
    """Lower-case word tokens with basic plural/tense folding."""
    return [stem(t) for t in re.findall(r"[a-zA-Z][a-zA-Z0-9+#._-]*[a-zA-Z0-9+#]|[a-zA-Z]", (text or "").lower())]


def stem(word: str) -> str:
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 4 and w.endswith("ed"):
        return w[:-2]
    if len(w) > 4 and w.endswith("es") and not w.endswith(("ses", "xes", "zes", "ches", "shes")):
        return w[:-1]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def keywords(text: str | None, limit: int = 40) -> list[tuple[str, int]]:
    """Return ``[(token, count), ...]`` sorted by frequency then alphabetically."""
    counts: dict[str, int] = {}
    for raw in re.findall(r"[a-zA-Z][a-zA-Z0-9+#._-]*[a-zA-Z0-9+#]|[a-zA-Z]", (text or "").lower()):
        if len(raw) < 2 or raw in STOPWORDS:
            continue
        tok = stem(raw)
        if len(tok) < 2 or tok in STOPWORDS:
            continue
        counts[tok] = counts.get(tok, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return ranked[:limit]


def title_case_skill(key: str) -> str:
    special = {
        "javascript": "JavaScript", "typescript": "TypeScript", "node.js": "Node.js", "next.js": "Next.js",
        "react": "React", "fastapi": "FastAPI", "postgresql": "PostgreSQL", "mysql": "MySQL",
        "mongodb": "MongoDB", "graphql": "GraphQL", "rest api": "REST APIs", "aws": "AWS", "gcp": "GCP",
        "ci/cd": "CI/CD", "nlp": "NLP", "llm": "LLM", "pytorch": "PyTorch", "tensorflow": "TensorFlow",
        "scikit-learn": "scikit-learn", "power bi": "Power BI", "ui/ux": "UI/UX", "html": "HTML",
        "css": "CSS", "sql": "SQL", "nosql": "NoSQL", "api": "API", "seo": "SEO", "crm": "CRM",
        "devops": "DevOps", "kubernetes": "Kubernetes", "docker": "Docker", "terraform": "Terraform",
        "java": "Java", "kotlin": "Kotlin", "golang": "Go", "c++": "C++", "c#": "C#", ".net": ".NET",
        "php": "PHP", "ruby": "Ruby", "rails": "Rails", "django": "Django", "flask": "Flask",
        "spring boot": "Spring Boot", "spark": "Apache Spark", "airflow": "Airflow", "dbt": "dbt",
        "tableau": "Tableau", "excel": "Excel", "git": "Git", "linux": "Linux", "jira": "Jira",
        "agile": "Agile", "scrum": "Scrum", "salesforce": "Salesforce", "hubspot": "HubSpot",
        "figma": "Figma", "looker": "Looker", "snowflake": "Snowflake", "databricks": "Databricks",
        "etl": "ETL", "elt": "ELT", "grpc": "gRPC", "mlops": "MLOps", "rag": "RAG", "nlp": "NLP",
        "llm": "LLM", "sem": "SEM", "fp&a": "FP&A", "gst": "GST", "sap": "SAP", "crm": "CRM",
        "sre": "SRE", "qa": "QA", "a11y": "A11y", "wcag": "WCAG", "hadoop": "Hadoop",
    }
    if key in special:
        return special[key]
    return " ".join(w.capitalize() for w in key.split())
