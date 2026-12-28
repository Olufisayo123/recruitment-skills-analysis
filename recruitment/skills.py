"""Skill taxonomy and text helpers.

The taxonomy is deliberately plain data so a recruitment team can extend it
for its own roles without touching the analysis logic. Each skill has a
canonical name, a category, aliases to search for, and related skills that
count as partial (transferable) evidence rather than a full match.
"""
from __future__ import annotations

import re

# name -> (category, [aliases], [related canonical names])
SKILLS: dict[str, tuple[str, list[str], list[str]]] = {
    # Data & engineering
    "Python": ("Data & Engineering", ["python"], ["SQL", "Data Analysis"]),
    "SQL": ("Data & Engineering", ["sql", "mysql", "postgresql", "postgres"], ["Python", "Data Analysis"]),
    "JavaScript": ("Data & Engineering", ["javascript", "js", "typescript"], ["React", "Node.js"]),
    "React": ("Data & Engineering", ["react", "react.js"], ["JavaScript"]),
    "Node.js": ("Data & Engineering", ["node.js", "nodejs", "node"], ["JavaScript"]),
    "Java": ("Data & Engineering", ["java"], ["Python"]),
    "AWS": ("Data & Engineering", ["aws", "amazon web services"], ["Azure", "Google Cloud"]),
    "Azure": ("Data & Engineering", ["azure", "microsoft azure"], ["AWS", "Google Cloud"]),
    "Google Cloud": ("Data & Engineering", ["google cloud", "gcp"], ["AWS", "Azure"]),
    "dbt": ("Data & Engineering", ["dbt"], ["SQL", "Snowflake"]),
    "Snowflake": ("Data & Engineering", ["snowflake"], ["SQL", "dbt"]),
    "Data Analysis": ("Data & Engineering", ["data analysis", "data analytics", "analysing data", "analyzing data"], ["SQL", "Excel", "Statistics"]),
    "Statistics": ("Data & Engineering", ["statistics", "statistical analysis", "statistical"], ["Data Analysis"]),
    "Machine Learning": ("Data & Engineering", ["machine learning", "ml models", "predictive modelling", "predictive modeling"], ["Python", "Statistics"]),
    "Excel": ("Data & Engineering", ["excel", "spreadsheets"], ["Data Analysis"]),
    "Power BI": ("Data & Engineering", ["power bi", "powerbi"], ["Data Analysis", "Tableau"]),
    "Tableau": ("Data & Engineering", ["tableau"], ["Data Analysis", "Power BI"]),
    "APIs": ("Data & Engineering", ["api", "apis", "rest api", "restful"], ["JavaScript", "Python"]),
    "Git": ("Data & Engineering", ["git", "github", "gitlab", "version control"], []),
    "Testing": ("Data & Engineering", ["unit testing", "automated testing", "test automation", "qa testing"], ["Git"]),
    # People / assessment / HR
    "Talent Assessment": ("People & Assessment", ["talent assessment", "psychometric", "psychometrics", "assessment design"], ["Interviewing", "Statistics"]),
    "Interviewing": ("People & Assessment", ["interviewing", "structured interviews", "candidate interviews"], ["Talent Assessment", "Recruitment"]),
    "Recruitment": ("People & Assessment", ["recruitment", "recruiting", "talent acquisition", "hiring"], ["Interviewing"]),
    "Stakeholder Management": ("People & Assessment", ["stakeholder management", "stakeholder engagement", "managing stakeholders"], ["Communication"]),
    "Coaching": ("People & Assessment", ["coaching", "mentoring", "mentored"], ["Communication"]),
    "Training Delivery": ("People & Assessment", ["training delivery", "delivering training", "facilitation", "workshops"], ["Communication", "Coaching"]),
    # Care & support
    "Personal Care": ("Care & Support", ["personal care", "washing and dressing", "bathing"], ["Safeguarding", "Manual Handling"]),
    "Safeguarding": ("Care & Support", ["safeguarding", "child protection", "adult protection"], ["Risk Assessment"]),
    "Manual Handling": ("Care & Support", ["manual handling", "moving and handling", "hoist"], ["Personal Care"]),
    "Medication Administration": ("Care & Support", ["medication administration", "administering medication", "medication"], ["Personal Care"]),
    "Care Planning": ("Care & Support", ["care planning", "care plans", "support plans"], ["Risk Assessment"]),
    "Risk Assessment": ("Care & Support", ["risk assessment", "risk assessments", "assessing risk"], ["Safeguarding"]),
    "Dementia Care": ("Care & Support", ["dementia"], ["Personal Care"]),
    "First Aid": ("Care & Support", ["first aid", "cpr"], []),
    "Driving Licence": ("Care & Support", ["driving licence", "driving license", "full uk driving"], []),
    # Cleaning & domestic
    "Commercial Cleaning": ("Cleaning & Domestic", ["commercial cleaning", "cleaning", "housekeeping", "domestic assistant"], ["COSHH", "Infection Control"]),
    "COSHH": ("Cleaning & Domestic", ["coshh", "chemical safety"], ["Health and Safety"]),
    "Infection Control": ("Cleaning & Domestic", ["infection control", "infection prevention"], ["Health and Safety", "Commercial Cleaning"]),
    "Health and Safety": ("Cleaning & Domestic", ["health and safety", "health & safety", "h&s"], ["Risk Assessment", "COSHH"]),
    # General professional
    "Communication": ("Professional", ["communication", "communicating", "written communication", "verbal communication"], ["Stakeholder Management"]),
    "Teamwork": ("Professional", ["teamwork", "team player", "working in a team", "collaboration"], ["Communication"]),
    "Leadership": ("Professional", ["leadership", "leading a team", "team leader", "line management", "managing a team"], ["Coaching", "Project Management"]),
    "Project Management": ("Professional", ["project management", "managing projects", "project delivery", "prince2", "agile", "scrum"], ["Leadership", "Stakeholder Management"]),
    "Customer Service": ("Professional", ["customer service", "customer support", "dealing with customers"], ["Communication"]),
    "Problem Solving": ("Professional", ["problem solving", "problem-solving", "troubleshooting"], ["Data Analysis"]),
    "Attention to Detail": ("Professional", ["attention to detail", "accuracy", "accurate record"], []),
    "Record Keeping": ("Professional", ["record keeping", "record-keeping", "documentation", "maintaining records"], ["Attention to Detail"]),
    "Time Management": ("Professional", ["time management", "prioritising", "prioritizing", "working to deadlines"], []),
    "Sales": ("Professional", ["sales", "selling", "business development"], ["Customer Service", "Negotiation"]),
    "Negotiation": ("Professional", ["negotiation", "negotiating"], ["Sales", "Stakeholder Management"]),
    "Budget Management": ("Professional", ["budget management", "managing budgets", "budgeting", "financial management"], ["Excel"]),
    "Report Writing": ("Professional", ["report writing", "writing reports", "written reports"], ["Communication", "Data Analysis"]),
    "Presentation Skills": ("Professional", ["presentation skills", "presenting", "presentations"], ["Communication"]),
}

DESIRABLE_MARKERS = ("desirable", "nice to have", "nice-to-have", "preferred", "advantageous", "a plus", "bonus")
STRONG_CUES = (
    "led", "leading", "delivered", "built", "designed", "implemented", "managed",
    "expert", "advanced", "senior", "years", "certified", "qualified", "trained",
    "responsible for", "achieved", "improved", "developed", "introduced",
)


def split_sentences(text: str) -> list[str]:
    """Split text into trimmed sentences/lines, keeping original wording."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [p.strip(" \t-•*") for p in parts if p and len(p.strip()) > 2]


def _alias_pattern(alias: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", re.IGNORECASE)


def find_sentence(text: str, aliases: list[str]) -> str | None:
    """Return the first sentence in *text* mentioning any alias, verbatim."""
    patterns = [_alias_pattern(a) for a in aliases]
    for sentence in split_sentences(text):
        if any(p.search(sentence) for p in patterns):
            return sentence
    return None


def extract_skills(text: str) -> list[dict]:
    """Extract taxonomy skills mentioned in *text* with verbatim evidence."""
    found = []
    for name, (category, aliases, related) in SKILLS.items():
        evidence = find_sentence(text, aliases)
        if evidence:
            lowered = evidence.lower()
            found.append({
                "skill": name,
                "category": category,
                "aliases": aliases,
                "related": related,
                "evidence": evidence,
                "desirable": any(m in lowered for m in DESIRABLE_MARKERS),
            })
    return found


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" .\"'")


def quote_is_verbatim(quote: str, source: str) -> bool:
    """True if *quote* appears in *source* (ignoring case/whitespace)."""
    q = normalise(quote)
    return bool(q) and q in normalise(source)
