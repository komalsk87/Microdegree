from __future__ import annotations

import asyncio
import json
import os
import uuid
from dataclasses import asdict
from datetime import date, time, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from agent import (
    Candidate,
    ResumeParseError,
    append_run_log,
    create_synthetic_demo_candidates,
    default_state,
    infer_minimum_years,
    infer_required_skills,
    load_state,
    extract_resume_text,
    parse_candidate_text,
    rank_candidates,
    save_state,
    schedule_interviews,
)
from llm_agent import (
    ResumeInput,
    create_review_chain,
    review_resume_batch,
)


APP_DIR = Path(__file__).resolve().parent
LOG_DIR = APP_DIR / "logs"
STATE_PATH = LOG_DIR / "agent_state.json"
EVENT_LOG_PATH = LOG_DIR / "events.jsonl"
JD_PATH = APP_DIR / "JD.txt"
load_dotenv(APP_DIR / ".env")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
TOP_CANDIDATE_COUNT = 15
INTERVIEW_DAYS = 5
BATCH_SIZE = 3

st.set_page_config(page_title="Resume review agent", page_icon=":material/assignment_ind:", layout="wide")

if "agent_state" not in st.session_state:
    try:
        persisted_state = load_state(STATE_PATH)
    except (OSError, ValueError) as error:
        st.error(f"Could not load local agent state: {error}")
        st.stop()
    if not persisted_state["job_description"] and JD_PATH.exists():
        try:
            persisted_state["job_description"] = JD_PATH.read_text(encoding="utf-8").strip()
        except OSError as error:
            st.warning(f"Could not read the starter job description: {error}")
    st.session_state["agent_state"] = persisted_state

state = st.session_state["agent_state"]
st.session_state.setdefault("upload_version", 0)
st.session_state.setdefault("authorization_version", 0)
st.session_state.setdefault("groq_disclosure_version", 0)
st.session_state.setdefault("schedule_review_version", 0)
st.session_state.setdefault(
    "job_description_input",
    state["job_description"],
)
st.session_state.setdefault(
    "required_skills_input",
    ", ".join(state["required_skills"])
    or ", ".join(infer_required_skills(state["job_description"])),
)
st.session_state.setdefault(
    "minimum_years_input",
    float(state["minimum_years"] or infer_minimum_years(state["job_description"])),
)
st.session_state.setdefault("clear_data_confirmed", False)
st.session_state.setdefault("schedule_timezone", "Asia/Kolkata")
st.session_state.setdefault("schedule_time_1", time(9, 0))
st.session_state.setdefault("schedule_time_2", time(13, 0))
st.session_state.setdefault("schedule_time_3", time(15, 0))


def clear_saved_data() -> None:
    clean_state = default_state()
    save_state(STATE_PATH, clean_state)
    append_run_log(EVENT_LOG_PATH, "local_data_cleared", 0)
    st.session_state["agent_state"] = clean_state
    st.session_state["job_description_input"] = ""
    st.session_state["required_skills_input"] = ""
    st.session_state["minimum_years_input"] = 0.0
    st.session_state["clear_data_confirmed"] = False
    st.session_state["upload_version"] += 1
    st.session_state["authorization_version"] += 1
    st.session_state["groq_disclosure_version"] += 1
    st.session_state["schedule_review_version"] += 1


def candidate_results() -> list[dict]:
    return rank_candidates(
        state["candidates"],
        state["required_skills"],
        float(state["minimum_years"]),
    )


st.title("Resume review agent")
st.caption("Local resume parsing, evidence-based scorecards, and draft interview planning.")
st.warning(
    "Use only candidate-provided or otherwise authorized resumes. Scores are advisory evidence "
    "for human review, not hiring decisions. Uploaded resume text and the job description are "
    "sent to Groq for AI analysis after you confirm disclosure. The app does not crawl websites "
    "or contact candidates."
)

setup_tab, scorecard_tab, schedule_tab, data_tab = st.tabs(
    ["Job and resumes", "Candidate scorecards", "Interview plan", "Local data and logs"]
)

with setup_tab:
    st.subheader("Define the role and add candidate resumes")
    st.caption(
        "Upload PDF, DOCX, or TXT resumes from an approved source. Scanned PDFs require OCR "
        "before upload. AI analysis sends extracted resume text and the job description to Groq."
    )
    if GROQ_API_KEY:
        st.success(f"Groq is configured for `{GROQ_MODEL}`. The API key is not displayed.")
    else:
        st.info(f"Add your Groq API key to `{APP_DIR / '.env'}` to enable AI analysis.")
    with st.form("resume_screening_form"):
        job_description = st.text_area(
            "Job description",
            key="job_description_input",
            height=230,
        )
        required_skills_text = st.text_input(
            "Required skills (comma-separated)",
            key="required_skills_input",
            help="The app suggests skills from the JD. Review and edit this list before screening.",
        )
        minimum_years = st.number_input(
            "Minimum relevant experience (years)",
            min_value=0.0,
            step=0.5,
            key="minimum_years_input",
            help="Set to 0 if experience is not a criterion. Review extracted candidate experience.",
        )
        uploaded_files = st.file_uploader(
            "Candidate resumes",
            type=["pdf", "docx", "txt"],
            accept_multiple_files=True,
            key=f"resume_upload_{st.session_state['upload_version']}",
        )
        authorized = st.checkbox(
            "I confirm I am authorized to process these candidate materials.",
            key=f"authorization_confirmed_{st.session_state['authorization_version']}",
        )
        groq_disclosure = st.checkbox(
            "I understand the full resume text and job description will be sent to Groq for AI analysis.",
            key=f"groq_disclosure_{st.session_state['groq_disclosure_version']}",
        )
        concurrency = st.slider(
            "Concurrent Groq requests",
            min_value=1,
            max_value=8,
            value=3,
            help="Limits parallel requests and displays progress as each resume is analyzed.",
        )
        submitted = st.form_submit_button(
            "Analyze resumes",
            type="primary",
            icon=":material/search:",
        )
        demo_submitted = st.form_submit_button(
            "Load 15 synthetic demo profiles",
            icon=":material/science:",
        )

    required_skills = [
        skill.strip()
        for skill in required_skills_text.split(",")
        if skill.strip()
    ]
    if demo_submitted:
        if not job_description.strip():
            st.error("Provide the job description before loading demo profiles.")
        elif not required_skills and minimum_years <= 0:
            st.error("Add at least one required skill or a minimum experience criterion.")
        else:
            demo_candidates = create_synthetic_demo_candidates(required_skills)
            new_state = {
                "job_description": job_description.strip(),
                "required_skills": required_skills,
                "minimum_years": float(minimum_years),
                "candidates": [asdict(candidate) for candidate in demo_candidates],
                "schedule": [],
                "llm_reviews": {},
                "llm_errors": {},
                "run_id": uuid.uuid4().hex[:12],
            }
            save_state(STATE_PATH, new_state)
            append_run_log(EVENT_LOG_PATH, "synthetic_demo_loaded", len(demo_candidates))
            st.session_state["agent_state"] = new_state
            state = new_state
            st.session_state["schedule_review_version"] += 1
            st.success("Loaded 15 fictional profiles for demonstration; no web data was fetched.")

    if submitted:
        st.session_state["authorization_version"] += 1
        st.session_state["groq_disclosure_version"] += 1
        if not authorized:
            st.error("Confirm authorization before analyzing candidate materials.")
        elif not groq_disclosure:
            st.error("Acknowledge the Groq data-transfer disclosure before AI analysis.")
        elif not GROQ_API_KEY:
            st.error(f"Set GROQ_API_KEY in `{APP_DIR / '.env'}` before analyzing resumes.")
        elif not job_description.strip():
            st.error("Provide the job description before screening.")
        elif not required_skills and minimum_years <= 0:
            st.error("Add at least one required skill or a minimum experience criterion.")
        elif not uploaded_files:
            st.error("Upload at least one candidate resume.")
        else:
            parsed_candidates: list[Candidate] = []
            resume_inputs: list[ResumeInput] = []
            parse_errors: list[str] = []
            progress = st.progress(0.0, text="Reading resumes locally")
            for index, uploaded_file in enumerate(uploaded_files):
                try:
                    resume_text = extract_resume_text(
                        uploaded_file.name,
                        uploaded_file.getvalue(),
                    )
                    candidate = parse_candidate_text(
                        uploaded_file.name,
                        resume_text,
                        required_skills,
                    )
                    parsed_candidates.append(candidate)
                    resume_inputs.append(
                        ResumeInput(
                            candidate_id=candidate.candidate_id,
                            filename=uploaded_file.name,
                            text=resume_text,
                        )
                    )
                except ResumeParseError as error:
                    parse_errors.append(str(error))
                progress.progress(
                    (index + 1) / len(uploaded_files),
                    text=f"Read {index + 1} of {len(uploaded_files)} files",
                )

            if parsed_candidates:
                try:
                    review_chain = create_review_chain(GROQ_API_KEY, GROQ_MODEL)
                    with st.status(
                        f"Running {GROQ_MODEL} reviews",
                        expanded=True,
                    ):
                        llm_progress = st.progress(0.0, text="Waiting for Groq")
                        progress_text = st.empty()

                        def report_progress(done: int, total: int, filename: str) -> None:
                            llm_progress.progress(
                                done / total,
                                text=f"AI-reviewed {done} of {total} resumes",
                            )
                            progress_text.caption(f"Completed: {filename}")

                        llm_reviews, llm_failures = asyncio.run(
                            review_resume_batch(
                                review_chain,
                                resume_inputs,
                                job_description.strip(),
                                required_skills,
                                float(minimum_years),
                                concurrency=concurrency,
                                on_progress=report_progress,
                            )
                        )
                except ValueError as error:
                    st.error(f"Could not configure the Groq structured-output review: {error}")
                else:
                    if not llm_reviews:
                        st.error("Groq produced no valid reviews; candidate results were not saved.")
                    else:
                        new_state = {
                            "job_description": job_description.strip(),
                            "required_skills": required_skills,
                            "minimum_years": float(minimum_years),
                            "candidates": [asdict(candidate) for candidate in parsed_candidates],
                            "schedule": [],
                            "llm_reviews": {
                                candidate_id: review.model_dump(mode="json")
                                for candidate_id, review in llm_reviews.items()
                            },
                            "llm_errors": {
                                failure.candidate_id: (
                                    f"{failure.filename}: {failure.message}"
                                )
                                for failure in llm_failures
                            },
                            "run_id": uuid.uuid4().hex[:12],
                        }
                        save_state(STATE_PATH, new_state)
                        append_run_log(
                            EVENT_LOG_PATH,
                            "resume_analysis_completed",
                            len(parsed_candidates),
                        )
                        append_run_log(
                            EVENT_LOG_PATH,
                            "llm_reviews_completed",
                            len(llm_reviews),
                        )
                        st.session_state["agent_state"] = new_state
                        state = new_state
                        st.session_state["schedule_review_version"] += 1
                        st.success(
                            f"Analyzed {len(parsed_candidates)} resume(s); "
                            f"{len(llm_reviews)} received valid LLM evidence reviews."
                        )
                        for failure in llm_failures:
                            st.warning(f"{failure.filename}: {failure.message}")
            if parse_errors:
                st.warning("Some resumes could not be processed:")
                for message in parse_errors:
                    st.write(f"- {message}")

    st.caption(f"Local state and minimal run events are stored under `{LOG_DIR}`.")

with scorecard_tab:
    st.subheader("Evidence-based candidate scorecards")
    if not state["candidates"]:
        st.info("Analyze authorized resumes to see candidate profiles and scorecards.")
    else:
        st.caption(
            "Score = required-skill evidence (70%) + experience evidence (30%) when both "
            "criteria are configured. If experience was not detected, the score is provisional "
            "and its evidence coverage is reduced. Verify every field against the resume."
        )
        profile_rows = [
            {
                "Candidate ID": candidate["candidate_id"],
                "Name": candidate["name"],
                "Email": candidate["email"],
                "Phone": candidate["phone"],
                "LinkedIn URL": candidate["linkedin_url"],
                "Years experience": candidate["years_experience"],
                "Skills found": ", ".join(candidate["skills"]),
            }
            for candidate in state["candidates"]
        ]
        profile_frame = pd.DataFrame(profile_rows)
        edited_profiles = st.data_editor(
            profile_frame,
            key=f"profile_editor_{state['run_id'] or 'empty'}",
            disabled=["Candidate ID"],
            num_rows="fixed",
            column_config={
                "Years experience": st.column_config.NumberColumn(
                    "Years experience",
                    min_value=0.0,
                    step=0.5,
                )
            },
            hide_index=True,
        )
        updated_candidates = []
        updated_count = 0
        updated_ids: list[str] = []
        candidates_by_id = {
            candidate["candidate_id"]: dict(candidate)
            for candidate in state["candidates"]
        }
        for row in edited_profiles.to_dict("records"):
            candidate = candidates_by_id[row["Candidate ID"]]
            years_value = row["Years experience"]
            years = None if pd.isna(years_value) else max(0.0, float(years_value))
            skills = [
                skill.strip()
                for skill in str(row["Skills found"] or "").split(",")
                if skill.strip()
            ]
            edited_values = {
                "name": str(row["Name"] or "").strip(),
                "email": str(row["Email"] or "").strip(),
                "phone": str(row["Phone"] or "").strip(),
                "linkedin_url": str(row["LinkedIn URL"] or "").strip(),
                "years_experience": years,
                "skills": skills,
            }
            if any(candidate.get(key) != value for key, value in edited_values.items()):
                candidate.update(edited_values)
                updated_count += 1
                updated_ids.append(candidate["candidate_id"])
            updated_candidates.append(candidate)

        if updated_count:
            state["candidates"] = updated_candidates
            state["schedule"] = []
            state.setdefault("llm_reviews", {})
            state.setdefault("llm_errors", {})
            for candidate_id in updated_ids:
                state["llm_reviews"].pop(candidate_id, None)
                state["llm_errors"][candidate_id] = (
                    "Profile fields changed after AI review; re-upload the resume to refresh it."
                )
            save_state(STATE_PATH, state)
            append_run_log(EVENT_LOG_PATH, "candidate_profiles_corrected", updated_count)
            st.session_state["schedule_review_version"] += 1

        results = candidate_results()
        score_rows = []
        for rank, result in enumerate(results, start=1):
            score_rows.append(
                {
                    "Rank": rank,
                    "Top 15": rank <= TOP_CANDIDATE_COUNT,
                    "Candidate": result["name"],
                    "Email": result["email"],
                    "Phone": result["phone"],
                    "LinkedIn URL": result["linkedin_url"],
                    "Years experience": result["years_experience"],
                    "Score / 100": result["score"],
                    "Skills score": result["skill_score"],
                    "Experience score": result["experience_score"],
                    "Evidence coverage %": result["evidence_coverage"],
                    "Review status": result["score_status"],
                    "Matched skills": ", ".join(result["matched_skills"]),
                    "Missing skills": ", ".join(result["missing_skills"]),
                    "AI review": (
                        "Complete"
                        if result["candidate_id"] in state.get("llm_reviews", {})
                        else (
                            "Needs rerun"
                            if result["candidate_id"] in state.get("llm_errors", {})
                            else "Not run"
                        )
                    ),
                    "Education": "; ".join(result["education"]),
                    "Resume file": result["source_file"],
                }
            )
        score_frame = pd.DataFrame(score_rows)
        st.dataframe(
            score_frame,
            column_config={
                "Score / 100": st.column_config.ProgressColumn(
                    "Score / 100",
                    min_value=0,
                    max_value=100,
                ),
                "Evidence coverage %": st.column_config.NumberColumn(
                    "Evidence coverage %",
                    format="%.1f%%",
                ),
            },
            hide_index=True,
        )
        st.download_button(
            "Download scorecards as CSV",
            data=score_frame.to_csv(index=False).encode("utf-8-sig"),
            file_name="candidate_scorecards.csv",
            mime="text/csv",
            icon=":material/download:",
        )
        st.caption(
            f"The interview-plan tab uses up to the top {TOP_CANDIDATE_COUNT} by score. "
            "All applicants remain visible here; no one is automatically rejected."
        )
        with st.expander("LLM evidence and reasoning"):
            reviews = state.get("llm_reviews", {})
            review_errors = state.get("llm_errors", {})
            for result in results:
                st.markdown(f"**{result['name']}**")
                review = reviews.get(result["candidate_id"])
                if review is None:
                    message = review_errors.get(result["candidate_id"])
                    if message:
                        st.warning(message)
                    else:
                        st.info("No LLM review was run for this local synthetic profile.")
                    continue
                st.write(review["summary"])
                st.write(
                    "Matched requirements: "
                    + (", ".join(review["matched_required_skills"]) or "None")
                )
                st.write(
                    "Requirements without evidence: "
                    + (", ".join(review["missing_required_skills"]) or "None")
                )
                if review["experience_evidence"]:
                    st.write(f"Experience quote: “{review['experience_evidence']}”")
                for evidence in review["skill_evidence"]:
                    st.write(f"{evidence['skill']}: “{evidence['quote']}”")
                if review["caveats"]:
                    st.write("Review notes: " + "; ".join(review["caveats"]))

with schedule_tab:
    st.subheader("Create a five-day draft interview plan")
    st.caption(
        "The plan groups up to 3 candidates per business day, with separate times for each "
        "interview. It creates a draft only; it does not send invitations or add calendar events."
    )
    results = candidate_results() if state["candidates"] else []
    today = date.today()
    suggested_start = today + timedelta(days=1)
    while suggested_start.weekday() >= 5:
        suggested_start += timedelta(days=1)

    with st.form("interview_plan_form"):
        start_date = st.date_input(
            "First interview day",
            value=suggested_start,
            key="schedule_start_date",
        )
        timezone_name = st.selectbox(
            "Timezone",
            ["Asia/Kolkata", "UTC", "America/New_York", "Europe/London"],
            key="schedule_timezone",
        )
        time_columns = st.columns(3)
        slot_times = [
            time_columns[0].time_input("Interview time 1", key="schedule_time_1"),
            time_columns[1].time_input("Interview time 2", key="schedule_time_2"),
            time_columns[2].time_input("Interview time 3", key="schedule_time_3"),
        ]
        reviewed = st.checkbox(
            "I reviewed the shortlist and approve creating a draft schedule.",
            key=f"schedule_review_confirmed_{st.session_state['schedule_review_version']}",
        )
        create_schedule = st.form_submit_button(
            "Generate draft schedule",
            type="primary",
            icon=":material/calendar_month:",
        )

    if create_schedule:
        st.session_state["schedule_review_version"] += 1
        if not reviewed:
            st.error("Review the scorecards and confirm before creating the draft schedule.")
        elif not results:
            st.error("Analyze candidate resumes before creating an interview plan.")
        else:
            try:
                draft_schedule = schedule_interviews(
                    results,
                    start_date,
                    slot_times,
                    timezone_name,
                    days=INTERVIEW_DAYS,
                    batch_size=BATCH_SIZE,
                )
            except ValueError as error:
                st.error(str(error))
            else:
                state["schedule"] = draft_schedule
                save_state(STATE_PATH, state)
                append_run_log(EVENT_LOG_PATH, "draft_interview_schedule_created", len(draft_schedule))
                st.success(f"Created {len(draft_schedule)} draft interview slot(s).")

    if state["schedule"]:
        schedule_frame = pd.DataFrame(
            [
                {
                    "Batch / day": slot["batch"],
                    "Date": slot["date"],
                    "Time": slot["time"],
                    "Timezone": slot["timezone"],
                    "Candidate": slot["candidate"],
                    "Email": slot["email"],
                    "Status": slot["status"],
                }
                for slot in state["schedule"]
            ]
        )
        st.dataframe(schedule_frame, hide_index=True)
        st.download_button(
            "Download draft schedule as CSV",
            data=schedule_frame.to_csv(index=False).encode("utf-8-sig"),
            file_name="draft_interview_schedule.csv",
            mime="text/csv",
            icon=":material/download:",
        )
    else:
        st.info("No draft schedule has been generated.")

with data_tab:
    st.subheader("Local state and run log")
    st.write(f"Saved candidates: **{len(state['candidates'])}**")
    st.write(f"Saved interview slots: **{len(state['schedule'])}**")
    st.code(str(STATE_PATH), language=None)
    st.caption(
        "The state file stores candidate contact details, parsed profile fields, criteria, "
        "and the draft schedule on this machine. The event log contains timestamps, event "
        "types, and counts only; it excludes resumes, names, emails, and job-description text."
    )
    if EVENT_LOG_PATH.exists():
        try:
            with EVENT_LOG_PATH.open("r", encoding="utf-8") as event_file:
                recent_events = [json.loads(line) for line in event_file if line.strip()][-20:]
        except (OSError, json.JSONDecodeError) as error:
            st.error(f"Could not read the local event log: {error}")
        else:
            st.dataframe(pd.DataFrame(recent_events), hide_index=True)
    else:
        st.info("No run events have been logged yet.")

    st.warning(
        "Deleting saved data removes the local candidate profiles, job criteria, and draft "
        "schedule. The minimal event log is retained."
    )
    st.checkbox(
        "I understand this deletes the locally saved candidate data.",
        key="clear_data_confirmed",
    )
    st.button(
        "Delete saved candidate data",
        type="secondary",
        icon=":material/delete:",
        disabled=not st.session_state["clear_data_confirmed"],
        on_click=clear_saved_data,
    )
