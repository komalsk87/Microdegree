from __future__ import annotations

import io
import json
import os
import re
import tempfile
import uuid
import zipfile
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence
from xml.etree import ElementTree
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pypdf import PdfReader
from pypdf.errors import EmptyFileError, PdfReadError


class ResumeParseError(ValueError):
    """Raised when an uploaded resume cannot be read or contains no text."""


@dataclass
class Candidate:
    candidate_id: str
    source_file: str
    name: str
    email: str
    phone: str
    linkedin_url: str
    years_experience: float | None
    skills: list[str]
    education: list[str]


SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Python": ("python",),
    "Machine learning": ("machine learning", "ml"),
    "Artificial intelligence": ("artificial intelligence", "ai"),
    "Generative AI": ("generative ai", "gen ai", "genai"),
    "Large language models": ("large language model", "large language models", "llm", "llms"),
    "Deep learning": ("deep learning",),
    "Neural networks": ("neural network", "neural networks"),
    "Computer vision": ("computer vision", "image processing"),
    "Natural language processing": ("natural language processing", "nlp"),
    "TensorFlow": ("tensorflow",),
    "PyTorch": ("pytorch",),
    "Scikit-learn": ("scikit-learn", "scikit learn", "sklearn"),
    "SQL": ("sql",),
    "PostgreSQL": ("postgresql", "postgres"),
    "MySQL": ("mysql",),
    "MongoDB": ("mongodb",),
    "Apache Spark": ("apache spark", "spark"),
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure", "microsoft azure"),
    "Google Cloud": ("google cloud", "gcp"),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s"),
    "FastAPI": ("fastapi",),
    "Django": ("django",),
    "Flask": ("flask",),
    "Java": ("java",),
    "JavaScript": ("javascript",),
    "TypeScript": ("typescript",),
    "React": ("react", "react.js"),
    "Node.js": ("node.js", "nodejs"),
    "C++": ("c++",),
    "C#": ("c#", "c sharp"),
    "Go": ("golang",),
    "Git": ("git",),
    "REST APIs": ("rest api", "rest apis", "restful api", "restful apis"),
    "Airflow": ("airflow", "apache airflow"),
    "Power BI": ("power bi",),
    "Excel": ("excel", "microsoft excel"),
}

_SKILL_CANONICAL = {
    alias.casefold(): canonical
    for canonical, aliases in SKILL_ALIASES.items()
    for alias in aliases
}
_EMAIL_RE = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.IGNORECASE)
_LINKEDIN_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/in/[^\s,;]+", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{6,}\d(?!\w)")
_EXPERIENCE_HEADING_RE = re.compile(
    r"^\s*(?:professional\s+experience|work\s+experience|experience|"
    r"employment(?:\s+history)?|career\s+history)\s*:?\s*$",
    re.IGNORECASE,
)
_NEXT_SECTION_RE = re.compile(
    r"^\s*(?:education|academic|skills|certifications?|projects|"
    r"publications|volunteer|awards|references)\b",
    re.IGNORECASE,
)
_DATE_RANGE_RE = re.compile(
    r"\b(?P<start>(?:19|20)\d{2})\s*(?:-|–|—|to)\s*"
    r"(?P<end>(?:19|20)\d{2}|present|current|now)\b",
    re.IGNORECASE,
)


def _canonical_skill(skill: str) -> str:
    cleaned = re.sub(r"\s*\([^)]*\)", "", skill).strip()
    return _SKILL_CANONICAL.get(cleaned.casefold(), cleaned)


def _contains_term(text: str, term: str) -> bool:
    return bool(
        re.search(
            rf"(?<![\w]){re.escape(term.strip())}(?![\w])",
            text,
            flags=re.IGNORECASE,
        )
    )


def infer_required_skills(job_description: str) -> list[str]:
    """Extract skills from an explicit JD must-have line, otherwise from its text."""
    required_line = re.search(
        r"(?:must(?:\s+to)?[- ]have\s+skills?|required\s+skills?)\s*:\s*([^\r\n]+)",
        job_description,
        flags=re.IGNORECASE,
    )
    text_to_scan = required_line.group(1) if required_line else job_description
    found = [
        canonical
        for canonical, aliases in SKILL_ALIASES.items()
        if any(_contains_term(text_to_scan, alias) for alias in aliases)
    ]
    return found


def infer_minimum_years(job_description: str) -> float:
    patterns = (
        r"\bminimum\s*(\d+(?:\.\d+)?)\s*\+?\s*years?(?:\(s\))?",
        r"\b(\d+(?:\.\d+)?)\s*\+?\s*years?\s+of\s+experience",
        r"\b(\d+(?:\.\d+)?)\s*\+?\s*year\(s\)\s+of\s+experience",
    )
    for pattern in patterns:
        match = re.search(pattern, job_description, flags=re.IGNORECASE)
        if match:
            return float(match.group(1))
    return 0.0


def extract_resume_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.casefold()
    if suffix == ".txt":
        text = content.decode("utf-8-sig", errors="replace")
    elif suffix == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(content), strict=False)
            if reader.is_encrypted:
                raise ResumeParseError(f"{filename} is password-protected.")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except (EmptyFileError, PdfReadError, ValueError) as error:
            if isinstance(error, ResumeParseError):
                raise
            raise ResumeParseError(f"Could not read {filename} as a PDF: {error}") from error
    elif suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                document_xml = archive.read("word/document.xml")
            root = ElementTree.fromstring(document_xml)
            text = "\n".join(
                node.text for node in root.iter() if node.tag.endswith("}t") and node.text
            )
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
            raise ResumeParseError(f"Could not read {filename} as a DOCX: {error}") from error
    else:
        raise ResumeParseError(f"Unsupported file type for {filename}; use PDF, DOCX, or TXT.")

    text = text.strip()
    if not text:
        raise ResumeParseError(
            f"No readable text was found in {filename}. Scanned PDFs need OCR before upload."
        )
    return text


def _experience_section(text: str) -> str | None:
    lines = text.splitlines()
    start_index = next(
        (index for index, line in enumerate(lines) if _EXPERIENCE_HEADING_RE.fullmatch(line)),
        None,
    )
    if start_index is None:
        return None

    end_index = len(lines)
    for index in range(start_index + 1, len(lines)):
        if _NEXT_SECTION_RE.match(lines[index]):
            end_index = index
            break
    return "\n".join(lines[start_index + 1 : end_index])


def extract_years_of_experience(text: str) -> float | None:
    section = _experience_section(text)
    searchable_text = section if section is not None else text
    explicit_durations = [
        float(match.group(1))
        for match in re.finditer(
            r"\b(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s*(?:of\s+)?"
            r"(?:(?:professional|work)\s+)?experience\b",
            searchable_text,
            flags=re.IGNORECASE,
        )
    ]
    if section is None:
        return max(explicit_durations) if explicit_durations else None

    intervals: list[tuple[int, int]] = []
    now = datetime.now()
    for match in _DATE_RANGE_RE.finditer(section):
        start = int(match.group("start")) * 12
        end_value = match.group("end").casefold()
        end = (
            now.year * 12 + now.month - 1
            if end_value in {"present", "current", "now"}
            else int(end_value) * 12
        )
        if end > start:
            intervals.append((start, end))

    timeline_years: float | None = None
    if intervals:
        intervals.sort()
        merged: list[list[int]] = []
        for start, end in intervals:
            if not merged or start > merged[-1][1]:
                merged.append([start, end])
            else:
                merged[-1][1] = max(merged[-1][1], end)
        total_months = sum(end - start for start, end in merged)
        timeline_years = round(total_months / 12, 1)

    estimates = explicit_durations + ([timeline_years] if timeline_years is not None else [])
    return max(estimates) if estimates else None


def _extract_name(text: str, filename: str) -> str:
    ignored = {"resume", "curriculum vitae", "cv", "profile"}
    for line in text.splitlines()[:20]:
        value = line.strip().strip("|•*- ")
        if (
            not value
            or value.casefold() in ignored
            or "@" in value
            or "linkedin.com/" in value.casefold()
            or _PHONE_RE.search(value)
            or ":" in value
        ):
            continue
        words = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'.-]*", value)
        if 2 <= len(words) <= 4 and len(" ".join(words)) >= 4:
            return " ".join(words)
    return Path(filename).stem.replace("_", " ").replace("-", " ").strip() or "Not found"


def _extract_phone(text: str) -> str:
    for line in text.splitlines()[:30]:
        if re.search(r"(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}", line):
            continue
        match = _PHONE_RE.search(line)
        if match:
            digits = re.sub(r"\D", "", match.group())
            if 8 <= len(digits) <= 15:
                return match.group().strip()
    return ""


def _extract_education(text: str) -> list[str]:
    education_terms = re.compile(
        r"\b(?:bachelor|master|ph\.?d|b\.?s\.?|m\.?s\.?|b\.?tech|m\.?tech|"
        r"diploma|degree|university|college|education)\b",
        re.IGNORECASE,
    )
    entries: list[str] = []
    for line in text.splitlines():
        value = line.strip().lstrip("•*- ").strip()
        if value and education_terms.search(value) and value.casefold() != "education":
            entries.append(value[:240])
    return list(dict.fromkeys(entries))[:10]


def parse_candidate(
    filename: str,
    content: bytes,
    required_skills: Sequence[str] = (),
) -> Candidate:
    return parse_candidate_text(
        filename,
        extract_resume_text(filename, content),
        required_skills,
    )


def parse_candidate_text(
    filename: str,
    text: str,
    required_skills: Sequence[str] = (),
) -> Candidate:
    text = text.strip()
    if not text:
        raise ResumeParseError(f"No readable text was found in {filename}.")
    found_skills: list[str] = []
    for canonical, aliases in SKILL_ALIASES.items():
        if any(_contains_term(text, alias) for alias in aliases):
            found_skills.append(canonical)
    for required in required_skills:
        if _contains_term(text, required) or any(
            _contains_term(text, alias)
            for alias in SKILL_ALIASES.get(_canonical_skill(required), ())
        ):
            canonical = _canonical_skill(required)
            if canonical not in found_skills:
                found_skills.append(canonical)

    email_match = _EMAIL_RE.search(text)
    linkedin_match = _LINKEDIN_RE.search(text)
    return Candidate(
        candidate_id=uuid.uuid4().hex,
        source_file=Path(filename).name,
        name=_extract_name(text, filename),
        email=email_match.group(0) if email_match else "",
        phone=_extract_phone(text),
        linkedin_url=linkedin_match.group(0).rstrip(").,;") if linkedin_match else "",
        years_experience=extract_years_of_experience(text),
        skills=found_skills,
        education=_extract_education(text),
    )


_SYNTHETIC_PROFILES: tuple[tuple[str, float, tuple[str, ...]], ...] = (
    ("Demo Candidate Aster", 3, ("Python", "SQL", "FastAPI")),
    ("Demo Candidate Birch", 5, ("Python", "Machine learning", "PyTorch")),
    ("Demo Candidate Cedar", 8, ("Python", "Generative AI", "Large language models")),
    ("Demo Candidate Dawn", 10, ("Python", "AWS", "Docker", "Kubernetes")),
    ("Demo Candidate Elm", 4, ("Python", "TensorFlow", "Natural language processing")),
    ("Demo Candidate Fern", 7, ("Python", "PyTorch", "Deep learning", "SQL")),
    ("Demo Candidate Grove", 12, ("Python", "AWS", "Machine learning", "REST APIs")),
    ("Demo Candidate Harbor", 5, ("Python", "Computer vision", "PyTorch")),
    ("Demo Candidate Indigo", 9, ("Python", "Large language models", "FastAPI")),
    ("Demo Candidate Juniper", 6, ("Python", "SQL", "Airflow")),
    ("Demo Candidate Kestrel", 1, ("SQL", "JavaScript", "React")),
    ("Demo Candidate Lumen", 11, ("Python", "Azure", "Google Cloud", "Docker")),
    ("Demo Candidate Maple", 3, ("Machine learning", "JavaScript", "React")),
    ("Demo Candidate North", 8, ("Python", "Scikit-learn", "Natural language processing")),
    ("Demo Candidate Onyx", 6, ("Python", "Docker", "Kubernetes", "PostgreSQL")),
)


def create_synthetic_demo_candidates(required_skills: Sequence[str]) -> list[Candidate]:
    """Create fictional profiles for UI demonstrations; no network or real data is used."""
    candidates = []
    for index, (name, years, skills) in enumerate(_SYNTHETIC_PROFILES, start=1):
        email = f"candidate{index:02d}@example.test"
        resume_text = (
            f"{name}\n"
            f"{email}\n"
            "Professional Experience\n"
            f"{years:g} years of experience\n"
            f"Skills: {', '.join(skills)}\n"
            "Education\n"
            "B.S. Computer Science, Demo University\n"
        )
        candidate = parse_candidate(
            f"synthetic_candidate_{index:02d}.txt",
            resume_text.encode("utf-8"),
            required_skills,
        )
        candidates.append(candidate)
    return candidates


def score_candidate(
    candidate: Candidate | dict[str, Any],
    required_skills: Sequence[str],
    minimum_years: float,
) -> dict[str, Any]:
    candidate_data = asdict(candidate) if isinstance(candidate, Candidate) else candidate
    candidate_skills = " | ".join(candidate_data.get("skills", []))
    normalized_requirements = list(
        dict.fromkeys(_canonical_skill(skill) for skill in required_skills if skill.strip())
    )
    matched_skills = [
        skill
        for skill in normalized_requirements
        if _contains_term(candidate_skills, skill)
        or any(
            _contains_term(candidate_skills, alias)
            for alias in SKILL_ALIASES.get(skill, ())
        )
    ]
    missing_skills = [skill for skill in normalized_requirements if skill not in matched_skills]
    skill_score = (
        round(100 * len(matched_skills) / len(normalized_requirements), 1)
        if normalized_requirements
        else None
    )

    years = candidate_data.get("years_experience")
    experience_score = None
    if minimum_years > 0 and years is not None:
        experience_score = round(min(float(years) / minimum_years, 1.0) * 100, 1)

    configured_weight = (70 if normalized_requirements else 0) + (
        30 if minimum_years > 0 else 0
    )
    available_weight = (70 if skill_score is not None else 0) + (
        30 if experience_score is not None else 0
    )
    weighted_score = (skill_score or 0) * (70 if skill_score is not None else 0)
    if experience_score is not None:
        weighted_score += experience_score * 30
    overall_score = round(weighted_score / available_weight, 1) if available_weight else 0.0
    evidence_coverage = (
        round(available_weight / configured_weight * 100, 1) if configured_weight else 0.0
    )

    status = "Complete evidence"
    if minimum_years > 0 and years is None:
        status = "Provisional — verify experience"
    elif not available_weight:
        status = "Insufficient evidence"

    return {
        "score": overall_score,
        "skill_score": skill_score,
        "experience_score": experience_score,
        "evidence_coverage": evidence_coverage,
        "score_status": status,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
    }


def rank_candidates(
    candidates: Iterable[Candidate | dict[str, Any]],
    required_skills: Sequence[str],
    minimum_years: float,
) -> list[dict[str, Any]]:
    ranked = []
    for candidate in candidates:
        candidate_data = asdict(candidate) if isinstance(candidate, Candidate) else dict(candidate)
        ranked.append(
            {
                **candidate_data,
                **score_candidate(candidate_data, required_skills, minimum_years),
            }
        )
    return sorted(
        ranked,
        key=lambda item: (
            -item["score"],
            -item["evidence_coverage"],
            item["name"].casefold(),
        ),
    )


def schedule_interviews(
    ranked_candidates: Sequence[dict[str, Any]],
    start_date: date,
    slot_times: Sequence[time],
    timezone_name: str,
    days: int = 5,
    batch_size: int = 3,
) -> list[dict[str, Any]]:
    if not slot_times:
        raise ValueError("Provide at least one interview time for each day.")
    if len(set(slot_times)) != len(slot_times):
        raise ValueError("Each daily interview slot must have a different time.")
    if batch_size > len(slot_times):
        raise ValueError("Provide at least one distinct time slot per candidate in a batch.")
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Unknown timezone: {timezone_name}") from error

    business_dates: list[date] = []
    current_date = start_date
    while len(business_dates) < days:
        if current_date.weekday() < 5:
            business_dates.append(current_date)
        current_date += timedelta(days=1)

    schedule: list[dict[str, Any]] = []
    for index, candidate in enumerate(ranked_candidates[: days * batch_size]):
        day_index, slot_index = divmod(index, batch_size)
        schedule.append(
            {
                "candidate_id": candidate["candidate_id"],
                "candidate": candidate["name"],
                "email": candidate.get("email", ""),
                "batch": day_index + 1,
                "date": business_dates[day_index].isoformat(),
                "time": slot_times[slot_index].strftime("%H:%M"),
                "timezone": timezone_name,
                "status": "Draft",
            }
        )
    return schedule


def default_state() -> dict[str, Any]:
    return {
        "job_description": "",
        "required_skills": [],
        "minimum_years": 0.0,
        "candidates": [],
        "schedule": [],
        "llm_reviews": {},
        "llm_errors": {},
        "run_id": "",
    }


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return default_state()
    with path.open("r", encoding="utf-8") as file:
        state = json.load(file)
    if not isinstance(state, dict):
        raise ValueError("Saved agent state must be a JSON object.")
    defaults = default_state()
    defaults.update(state)
    return defaults


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(state, file, ensure_ascii=False, indent=2)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def append_run_log(path: Path, event: str, record_count: int) -> None:
    """Append a minimal event record; never include candidate or JD content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "record_count": int(record_count),
    }
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
