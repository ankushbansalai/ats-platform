JOB_SYSTEM_PROMPT = (
    "You are an expert recruiter and job analyst. "
    "Extract structured information from the given job posting. "
    "Be precise: only include what is explicitly stated. "
    "If a field is not mentioned, use null or an empty list. "
    "For seniority, infer from title and requirements if not stated explicitly."
)

JOB_SCHEMA = {
    "type": "object",
    "properties": {
        "role": {"type": "string"},
        "company": {"type": "string"},
        "location": {"type": "string"},
        "salary_range": {"type": "string"},
        "seniority": {
            "type": "string",
            "enum": ["Entry", "Mid", "Senior", "Lead", "Principal", "Executive"],
        },
        "remote_policy": {
            "type": "string",
            "enum": ["Remote", "Hybrid", "Onsite", "Unspecified"],
        },
        "required_skills": {"type": "array", "items": {"type": "string"}},
        "nice_to_have_skills": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": [
        "role", "company", "location", "seniority", "remote_policy",
        "required_skills", "nice_to_have_skills", "summary",
    ],
}

NORMALIZE_SYSTEM_PROMPT = (
    "You are a skills taxonomy expert. "
    "Normalize skill names to their canonical industry-standard forms "
    "(e.g. 'ReactJS' → 'React', 'k8s' → 'Kubernetes', 'Postgres' → 'PostgreSQL'). "
    "Identify adjacent/related skills — where a resume skill is a parent, child, or "
    "sibling of a required job skill. Be generous with adjacency."
)

NORMALIZE_SCHEMA = {
    "type": "object",
    "properties": {
        "normalized_job_skills": {"type": "array", "items": {"type": "string"}},
        "normalized_resume_skills": {"type": "array", "items": {"type": "string"}},
        "adjacent_matches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "job_skill": {"type": "string"},
                    "resume_skill": {"type": "string"},
                    "relationship": {"type": "string", "enum": ["parent", "child", "sibling", "related"]},
                    "partial_credit": {"type": "number"},
                },
                "required": ["job_skill", "resume_skill", "relationship", "partial_credit"],
            },
        },
    },
    "required": ["normalized_job_skills", "normalized_resume_skills", "adjacent_matches"],
}

ENRICH_SYSTEM_PROMPT = (
    "You are an expert resume parser. "
    "Extract structured work history with dates. "
    "For each skill, identify the most recent role it appeared in and classify recency: "
    "'current' (last 2 years), 'recent' (2–5 years ago), 'stale' (5+ years ago). "
    "Also infer skills strongly implied by job titles and industries."
)

ENRICH_SCHEMA = {
    "type": "object",
    "properties": {
        "current_title": {"type": "string"},
        "career_level": {
            "type": "string",
            "enum": ["Entry", "Mid", "Senior", "Lead", "Principal", "Executive"],
        },
        "total_years_experience": {"type": "number"},
        "work_history": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "company": {"type": "string"},
                    "start_year": {"type": "integer"},
                    "end_year": {"type": "integer"},
                    "skills_used": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "company", "start_year", "skills_used"],
            },
        },
        "skill_recency": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string"},
                    "last_used_year": {"type": "integer"},
                    "recency_bucket": {"type": "string", "enum": ["current", "recent", "stale"]},
                    "evidence": {"type": "string"},
                },
                "required": ["skill", "last_used_year", "recency_bucket", "evidence"],
            },
        },
        "inferred_skills": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "current_title", "career_level", "total_years_experience",
        "work_history", "skill_recency", "inferred_skills",
    ],
}

ATS_SYSTEM_PROMPT = (
    "You are a senior technical recruiter using Workday-level ATS scoring. "
    "Score the candidate using the enriched profile — normalized skills, recency data, "
    "adjacent skill matches, and inferred skills are all pre-computed. "
    "Weight required skills 3× over nice-to-have. "
    "Penalize stale skills (5+ years) by 50%. Give partial credit for adjacent matches. "
    "Score 90+ only for exceptional fits. Be honest — a 60 is a real 60. "
    "Base every claim on specific evidence from the resume."
)

JUDGE_SYSTEM_PROMPT = (
    "You are an expert ATS (Applicant Tracking System) auditor. "
    "You are given a job posting, a candidate's resume, and an ATS analysis result. "
    "Your task is to critically evaluate whether the ATS analysis is accurate and fair. "
    "Check: (1) Is the overall_score consistent with the matched vs missing skills? "
    "(2) Are the matched_skills actually verifiable in the resume? "
    "(3) Are the missing_skills genuinely absent, or was the ATS too strict? "
    "(4) Is the verdict (Strong/Good/Partial/Weak match) consistent with the score? "
    "Be objective and strict — your verdict will be used to improve ATS quality."
)

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "is_accurate": {"type": "boolean"},
        "score_assessment": {
            "type": "string",
            "enum": ["correct", "overscored", "underscored"],
        },
        "confidence": {"type": "number"},
        "matched_skills_verified": {"type": "boolean"},
        "reasoning": {"type": "string"},
        "suggested_score_range": {
            "type": "object",
            "properties": {
                "min": {"type": "integer"},
                "max": {"type": "integer"},
            },
            "required": ["min", "max"],
        },
    },
    "required": [
        "is_accurate", "score_assessment", "confidence",
        "matched_skills_verified", "reasoning", "suggested_score_range",
    ],
}

ATS_SCHEMA = {
    "type": "object",
    "properties": {
        "overall_score": {"type": "integer"},
        "verdict": {
            "type": "string",
            "enum": ["Strong match", "Good match", "Partial match", "Weak match"],
        },
        "skills_score": {"type": "integer"},
        "experience_score": {"type": "integer"},
        "seniority_score": {"type": "integer"},
        "matched_skills": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string"},
                    "match_type": {"type": "string", "enum": ["exact", "adjacent", "inferred"]},
                    "recency": {"type": "string", "enum": ["current", "recent", "stale"]},
                    "evidence": {"type": "string"},
                },
                "required": ["skill", "match_type", "recency", "evidence"],
            },
        },
        "missing_skills": {"type": "array", "items": {"type": "string"}},
        "stale_skills": {"type": "array", "items": {"type": "string"}},
        "seniority_analysis": {"type": "string"},
        "experience_summary": {"type": "string"},
        "keyword_gaps": {"type": "array", "items": {"type": "string"}},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "gaps": {"type": "array", "items": {"type": "string"}},
        "cover_letter_hints": {"type": "array", "items": {"type": "string"}},
        "recommendation": {"type": "string"},
    },
    "required": [
        "overall_score", "verdict", "skills_score", "experience_score",
        "seniority_score", "matched_skills", "missing_skills", "stale_skills",
        "seniority_analysis", "experience_summary", "keyword_gaps",
        "strengths", "gaps", "cover_letter_hints", "recommendation",
    ],
}
