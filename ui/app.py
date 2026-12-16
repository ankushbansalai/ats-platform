import io
import os
import time

import httpx
import streamlit as st

API_BASE = os.environ.get("API_BASE", "http://api:8000")


def api(method: str, path: str, token: str = "", **kwargs) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.request(method, f"{API_BASE}{path}", headers=headers, timeout=60, **kwargs)


def _err(r: httpx.Response, fallback: str = "An error occurred") -> str:
    try:
        return r.json().get("detail", fallback)
    except Exception:
        return f"{fallback} (HTTP {r.status_code})"


def _render_ats(result: dict):
    score = result.get("overall_score", 0)
    verdict = result.get("verdict", "")
    color = "green" if score >= 80 else "orange" if score >= 60 else "red"

    st.markdown(f"## :{color}[{score}/100 — {verdict}]")

    c1, c2, c3 = st.columns(3)
    c1.metric("Skills", f"{result.get('skills_score', 0)}/100")
    c2.metric("Experience", f"{result.get('experience_score', 0)}/100")
    c3.metric("Seniority", f"{result.get('seniority_score', 0)}/100")

    matched = result.get("matched_skills", [])
    if matched:
        st.subheader("Matched Skills")
        for s in matched:
            icon = {"exact": "✅", "adjacent": "🔄", "inferred": "💡"}.get(s["match_type"], "•")
            age_icon = {"current": "🟢", "recent": "🟡", "stale": "🔴"}.get(s["recency"], "")
            st.markdown(f"{icon} {age_icon} **{s['skill']}** ({s['match_type']}) — {s['evidence']}")

    missing = result.get("missing_skills", [])
    if missing:
        st.subheader("Missing Skills")
        st.write(", ".join(missing))

    gaps = result.get("keyword_gaps", [])
    if gaps:
        st.subheader("Keyword Gaps (add to resume)")
        st.write(", ".join(gaps))

    with st.expander("Strengths"):
        for s in result.get("strengths", []):
            st.write(f"• {s}")

    with st.expander("Gaps"):
        for g in result.get("gaps", []):
            st.write(f"• {g}")

    with st.expander("Cover Letter Hints"):
        for h in result.get("cover_letter_hints", []):
            st.write(f"• {h}")

    st.info(result.get("recommendation", ""))


def _render_feedback_and_judge(score_id: str, token: str):
    st.divider()
    st.subheader("Rate this result")
    fb_col1, fb_col2 = st.columns(2)
    if fb_col1.button("👍 Accurate", key=f"thumbs_up_{score_id}"):
        r = api("POST", f"/scores/{score_id}/feedback", token=token, json={"is_positive": True})
        if r.status_code == 200:
            st.success("Thanks for the feedback!")
        else:
            st.error(_err(r, "Could not save feedback"))
    if fb_col2.button("👎 Inaccurate", key=f"thumbs_down_{score_id}"):
        r = api("POST", f"/scores/{score_id}/feedback", token=token, json={"is_positive": False})
        if r.status_code == 200:
            st.success("Thanks for the feedback!")
        else:
            st.error(_err(r, "Could not save feedback"))

    st.divider()
    if st.button("🤖 Run AI Judge", key=f"judge_{score_id}"):
        with st.spinner("Asking AI judge to audit this result..."):
            r = api("POST", f"/scores/{score_id}/judge", token=token)
            if r.status_code != 202:
                st.error(_err(r, "Could not start AI judge"))
            else:
                for _ in range(20):
                    time.sleep(3)
                    poll = api("GET", f"/scores/{score_id}/eval", token=token)
                    if poll.status_code == 200:
                        v = poll.json()
                        accurate_icon = "✅" if v["is_accurate"] else "❌"
                        assessment_color = {"correct": "green", "overscored": "orange", "underscored": "red"}.get(
                            v["score_assessment"], "blue"
                        )
                        st.markdown(
                            f"### AI Judge: {accurate_icon} :{assessment_color}[{v['score_assessment'].title()}]"
                        )
                        st.markdown(
                            f"**Confidence:** {int(v['confidence'] * 100)}% | "
                            f"**Suggested range:** {v['suggested_score_min']}–{v['suggested_score_max']}"
                        )
                        st.info(v["reasoning"])
                        break
                else:
                    st.warning("Judge is taking longer than expected. Try refreshing.")


# ── Session defaults ────────────────────────────────────────────────────────
for key in ("token", "job_id", "job_data", "resume_id", "score_id", "score_result"):
    if key not in st.session_state:
        st.session_state[key] = None

st.set_page_config(page_title="ATS Platform", page_icon="🎯", layout="wide")
st.title("🎯 ATS Platform")

# ── Auth sidebar ─────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Account")
    email = st.text_input("Email")
    password = st.text_input("Password", type="password")

    col1, col2 = st.columns(2)
    if col1.button("Register"):
        r = api("POST", "/auth/register", json={"email": email, "password": password})
        if r.status_code == 201:
            st.session_state.token = r.json()["access_token"]
            st.success("Registered!")
        else:
            st.error(_err(r, "Registration failed"))

    if col2.button("Login"):
        r = api("POST", "/auth/login", json={"email": email, "password": password})
        if r.status_code == 200:
            st.session_state.token = r.json()["access_token"]
            st.success("Logged in!")
        else:
            st.error(_err(r, "Invalid credentials"))

    if st.session_state.token:
        st.caption("✅ Authenticated")
        if st.button("Logout"):
            for k in ("token", "job_id", "job_data", "resume_id"):
                st.session_state[k] = None
            st.rerun()

if not st.session_state.token:
    st.info("Register or log in to get started.")
    st.stop()

token = st.session_state.token

# ── Step 1: Parse job ────────────────────────────────────────────────────────
st.header("Step 1 — Parse Job Posting")

tab_text, tab_url = st.tabs(["Paste text", "Job URL"])
with tab_text:
    job_text = st.text_area("Job description", height=200, key="job_text_input")
with tab_url:
    job_url = st.text_input("Job posting URL", key="job_url_input")

if st.button("Parse Job"):
    text = st.session_state.get("job_text_input", "")
    url = st.session_state.get("job_url_input", "")
    if not text and not url:
        st.error("Paste text or enter a URL.")
    else:
        with st.spinner("Parsing job posting..."):
            r = api("POST", "/jobs", token=token, json={"text": text, "url": url})
        if r.status_code == 201:
            data = r.json()
            st.session_state.job_id = data["id"]
            st.session_state.job_data = data["parsed_data"]
            st.success(f"Job parsed! ID: {data['id']}")
        else:
            st.error(_err(r, "Error parsing job"))

if st.session_state.job_data:
    j = st.session_state.job_data
    st.subheader(f"{j.get('role', '—')} @ {j.get('company', '—')}")
    col1, col2, col3 = st.columns(3)
    col1.metric("Seniority", j.get("seniority", "—"))
    col2.metric("Remote", j.get("remote_policy", "—"))
    col3.metric("Location", j.get("location", "—"))

    req = j.get("required_skills", [])
    nice = j.get("nice_to_have_skills", [])
    if req:
        st.write("**Required skills:**", ", ".join(req))
    if nice:
        st.write("**Nice to have:**", ", ".join(nice))

# ── Step 2: Upload resume ────────────────────────────────────────────────────
st.divider()
st.header("Step 2 — Upload Resume")

resume_file = st.file_uploader("Upload PDF resume", type=["pdf"])
resume_text = st.text_area("Or paste resume text", height=150)

if st.button("Upload & Enrich Resume"):
    r = None
    if not st.session_state.job_id:
        st.error("Parse a job first.")
    elif resume_file:
        with st.spinner("Enriching resume..."):
            r = api(
                "POST", "/resumes", token=token,
                files={"file": (resume_file.name, resume_file.read(), "application/pdf")},
            )
    elif resume_text:
        with st.spinner("Enriching resume..."):
            r = api("POST", "/resumes", token=token, data={"text": resume_text})
    else:
        st.error("Upload a PDF or paste your resume.")

    if r and r.status_code == 201:
        st.session_state.resume_id = r.json()["id"]
        st.success(f"Resume uploaded! ID: {r.json()['id']}")
    elif r:
        st.error(_err(r, "Error uploading resume"))

# ── Step 3: Score ────────────────────────────────────────────────────────────
st.divider()
st.header("Step 3 — ATS Score")

if st.session_state.job_id and st.session_state.resume_id:
    if st.button("Run ATS Scoring"):
        with st.spinner("Submitting scoring request..."):
            r = api(
                "POST", "/scores", token=token,
                json={"job_id": st.session_state.job_id, "resume_id": st.session_state.resume_id},
            )
        if r.status_code != 202:
            st.error(_err(r, "Error submitting scoring request"))
        else:
            score_id = r.json()["id"]
            st.info(f"Scoring queued (ID: {score_id}). Waiting for result...")
            progress = st.progress(0)
            for i in range(60):
                time.sleep(3)
                progress.progress(min(int((i + 1) / 60 * 100), 95))
                poll = api("GET", f"/scores/{score_id}", token=token)
                poll_data = poll.json()
                if poll_data["status"] == "completed":
                    progress.progress(100)
                    st.session_state.score_id = score_id
                    st.session_state.score_result = poll_data["result"]
                    st.rerun()
                    break
                elif poll_data["status"] == "failed":
                    st.error("Scoring failed. Please try again.")
                    break
            else:
                st.warning("Scoring is taking longer than expected. Refresh and check /scores/{id} manually.")
else:
    st.info("Complete Steps 1 and 2 to run ATS scoring.")

# ── Results (persist across button clicks) ───────────────────────────────────
if st.session_state.score_result:
    st.divider()
    st.success("Scoring complete!")
    _render_ats(st.session_state.score_result)
    score_id = st.session_state.score_id
    variant_r = api("GET", f"/scores/{score_id}/variant", token=token)
    if variant_r.status_code == 200:
        v = variant_r.json()
        st.caption(
            f"🧪 Experiment variant: **{v['variant']}** "
            f"| Prompt: `{v['prompt_name']}` "
            f"| Experiment: `{v['experiment_id'][:8]}...`"
        )
    _render_feedback_and_judge(score_id, token)
