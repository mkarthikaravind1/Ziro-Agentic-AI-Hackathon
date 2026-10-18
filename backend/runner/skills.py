"""Skill vocabulary and deterministic skill spotting.

The same spotter is used to read the CV, to match job requirements and to audit
cover notes, so all three agree on what counts as "mentioning a skill".
"""
import re

# canonical name -> aliases (case-insensitive unless listed in CASE_SENSITIVE)
LEXICON: dict[str, list[str]] = {
    "Python": ["python"],
    "Java": ["java"],
    "JavaScript": ["javascript", "js"],
    "TypeScript": ["typescript", "ts"],
    "C": ["C"],
    "C++": ["c++", "cpp"],
    "C#": ["c#"],
    "Go": ["golang"],
    "SQL": ["sql"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
    "React": ["react", "react.js", "reactjs"],
    "Node.js": ["node.js", "nodejs", "node js"],
    "Angular": ["angular"],
    "FastAPI": ["fastapi"],
    "Django": ["django"],
    "Flask": ["flask"],
    "pandas": ["pandas"],
    "NumPy": ["numpy"],
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "Transformers": ["transformers"],
    "NLP": ["nlp", "natural language processing"],
    "Machine Learning": ["machine learning"],
    "Computer Vision": ["computer vision", "opencv"],
    "Statistics": ["statistics"],
    "Excel": ["excel", "ms excel"],
    "Power BI": ["power bi", "powerbi"],
    "Tableau": ["tableau"],
    "Git": ["git"],
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Linux": ["linux"],
    "CI/CD": ["ci/cd", "continuous integration"],
    "AWS": ["aws", "amazon web services"],
    "Azure": ["azure"],
    "GCP": ["gcp", "google cloud"],
    "Terraform": ["terraform"],
    "MLOps": ["mlops"],
    "RTOS": ["rtos"],
    "MongoDB": ["mongodb"],
    "PostgreSQL": ["postgresql", "postgres"],
    "Figma": ["figma"],
    "SEO": ["seo"],
    "Content Writing": ["content writing"],
    "Copy Editing": ["copy editing", "copyediting"],
    "Communication": ["communication skills", "communication"],
}
CASE_SENSITIVE = {"C"}

_PATTERNS = [
    (canon, re.compile(r"(?<![A-Za-z0-9+#])" + re.escape(alias) + r"(?![A-Za-z0-9+#])",
                       0 if alias in CASE_SENSITIVE else re.IGNORECASE))
    for canon, aliases in LEXICON.items()
    for alias in aliases
]
_BY_ALIAS = {alias.lower(): canon for canon, aliases in LEXICON.items() for alias in aliases + [canon]}


def normalise_text(text: str) -> str:
    return " ".join(text.split())


def canonical_skill(name: str) -> str:
    """Canonical name for a skill label; unknown skills keep their own (trimmed) name."""
    return _BY_ALIAS.get(name.strip().lower(), name.strip())


def find_skills(text: str, extra: list[str] = ()) -> list[tuple[str, int, int]]:
    """All skill mentions as (canonical, start, end), including ad-hoc `extra` skill names."""
    hits = [(canon, m.start(), m.end()) for canon, pat in _PATTERNS for m in pat.finditer(text)]
    for name in extra:
        if canonical_skill(name) in LEXICON:
            continue
        pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(name.strip()) + r"(?![A-Za-z0-9])", re.IGNORECASE)
        hits += [(name.strip(), m.start(), m.end()) for m in pat.finditer(text)]
    # Longest match wins where hits overlap ("node js" counts once, not also as "js").
    hits.sort(key=lambda h: (h[1], -(h[2] - h[1])))
    kept, last_end = [], -1
    for h in hits:
        if h[1] >= last_end:
            kept.append(h)
            last_end = h[2]
    return kept


def quote_around(text: str, start: int, end: int, lo: int = 0, hi: int | None = None, width: int = 110) -> str:
    """The clause around a match, kept inside [lo, hi) and cut at sentence/clause boundaries."""
    hi = len(text) if hi is None else hi
    a, b = max(lo, start - width), min(hi, end + width)
    cut = max(text.rfind(sep, a, start) + len(sep) if text.rfind(sep, a, start) != -1 else a
              for sep in (". ", " | "))
    a = cut if cut > a else (text.find(" ", a, start) + 1 or a if a > lo else a)
    stops = [i for i in (text.find(sep, end, b) for sep in (". ", "; ", " | ")) if i != -1]
    b = min(stops) + 1 if stops else (text.rfind(" ", end, b) if b < hi and text.rfind(" ", end, b) != -1 else b)
    return text[a:b].strip(" ;|")
