"""Turn a claim into a stored, explainable verdict.

With GROQ_API_KEY set, a LangGraph agent drafts the verdict. Otherwise, and
whenever that agent fails, a deterministic local heuristic scores the claim.
The local path never invents a "Likely False" result just because a model
call did not run.
"""

import json
import logging
import os

from backend.config import GEMINI_API_KEY, GROQ_API_KEY
from backend.database import get_db_connection
from backend.services.asm import calculate_viral_propagation_risk
from backend.services.explainer import generate_explanation_and_highlights
from backend.services.retriever import retrieve_fact_checks
from backend.services.veracity import calculate_veracity_score

logger = logging.getLogger("emews.analysis")

ALLOWED_VERDICTS = {"Likely True", "Suspicious", "Likely False", "Uncertain"}
VALID_EVIDENCE_TYPES = {"support", "refute", "fact-check", "web-search"}
VALID_HIGHLIGHT_CATEGORIES = {"sensational", "fallacy", "unverified"}


def _agent_requested() -> bool:
    if GROQ_API_KEY:
        return True
    return os.environ.get("EMEWS_FORCE_AGENT", "").lower() in {"1", "true", "yes"}


def _clamp_percent(value, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(number, 100.0))


def normalize_evidence(items) -> list:
    cleaned = []
    for item in items or []:
        if not isinstance(item, dict) or item.get("error"):
            continue
        evidence_type = item.get("type") or "fact-check"
        if evidence_type not in VALID_EVIDENCE_TYPES:
            evidence_type = "fact-check"
        source = item.get("source") or "Unknown"
        retrieval = item.get("retrieval") or ""
        if retrieval == "bundled_keyword_index" and "bundled index" not in source.lower():
            source = f"{source} (bundled index)"
        try:
            similarity = float(item.get("similarity_score") or 0.0)
        except (TypeError, ValueError):
            similarity = 0.0
        cleaned.append({
            "title": str(item.get("title") or "Untitled")[:300],
            "snippet": str(item.get("snippet") or item.get("body") or "")[:1000],
            "url": str(item.get("url") or item.get("href") or "")[:1000],
            "source": source[:200],
            "type": evidence_type,
            "similarity_score": max(0.0, min(similarity, 1.0)),
            "rating": str(item.get("rating") or ""),
            "retrieval": retrieval,
        })
    return cleaned


def evidence_note(evidence: list) -> str | None:
    notes = []
    retrievals = {item.get("retrieval") for item in evidence}
    if "bundled_keyword_index" in retrievals:
        notes.append(
            "Some matches come from a small bundled keyword index of published "
            "fact checks, not a live search."
        )
    if "google_fact_check_api" in retrievals:
        notes.append("Some matches come from the Google Fact Check Tools API.")
    if any(item.get("type") == "web-search" for item in evidence):
        notes.append("Web search snippets are unlabeled pages, not fact-check verdicts.")
    return " ".join(notes) or None


def normalize_highlights(highlights) -> list:
    cleaned = []
    seen = set()
    for item in highlights or []:
        if not isinstance(item, dict):
            continue
        phrase = str(item.get("phrase") or "").strip()
        if not phrase:
            continue
        key = phrase.lower()
        if key in seen:
            continue
        seen.add(key)
        category = item.get("category")
        if category not in VALID_HIGHLIGHT_CATEGORIES:
            category = "unverified"
        cleaned.append({"phrase": phrase[:200], "category": category})
        if len(cleaned) == 8:
            break
    return cleaned


def persist_analysis(
    *,
    final_text: str,
    claim_text: str,
    source_url: str | None,
    domain_name: str | None,
    verdict: str,
    confidence: float,
    overall_risk: float,
    explanation: str,
    metrics: dict,
    evidence: list,
    highlights: list,
    image_analysis: dict | None,
) -> int | None:
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO posts (
                text, claim_text, url, domain, verdict, confidence, overall_risk, explanation,
                linguistic_bias, domain_credibility, evidence_contradiction, image_analysis
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                final_text,
                claim_text,
                source_url,
                domain_name,
                verdict,
                confidence,
                overall_risk,
                explanation,
                metrics.get("linguistic_bias"),
                metrics.get("domain_credibility"),
                metrics.get("evidence_contradiction"),
                json.dumps(image_analysis) if image_analysis else None,
            ),
        )
        post_id = cursor.lastrowid
        for item in evidence:
            cursor.execute(
                """
                INSERT INTO evidence (post_id, title, snippet, url, source, type, similarity_score)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    post_id,
                    item["title"],
                    item["snippet"],
                    item["url"],
                    item["source"],
                    item["type"],
                    item["similarity_score"],
                ),
            )
        for item in highlights:
            cursor.execute(
                """
                INSERT INTO highlights (post_id, phrase, category)
                VALUES (?, ?, ?)
                """,
                (post_id, item["phrase"], item["category"]),
            )
        conn.commit()
        return post_id
    except Exception:
        conn.rollback()
        logger.exception("Could not store analysis")
        return None
    finally:
        conn.close()


def _load_post(post_id: int):
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _image_mismatch(image_analysis: dict | None):
    if not image_analysis or image_analysis.get("status") != "complete":
        return None
    try:
        return float(image_analysis.get("mismatch_score"))
    except (TypeError, ValueError):
        return None


async def analyze_and_persist(
    *,
    claim_text: str,
    final_text: str,
    source_url: str | None,
    domain_name: str | None,
    image_analysis: dict | None,
) -> dict:
    agent_result = None
    agent_note = None
    if _agent_requested():
        try:
            from backend.services.agent import run_agentic_analysis

            agent_result = await run_agentic_analysis(
                claim_text=claim_text,
                source_url=source_url,
                final_text=final_text,
                domain_name=domain_name,
                image_analysis=image_analysis,
            )
        except Exception:
            logger.exception("Agent analysis failed; using the local heuristic")
            agent_note = "The Groq agent did not finish. This score is from the local heuristic."

    submitted = bool(agent_result and agent_result.get("submitted"))
    if submitted:
        evidence = normalize_evidence(agent_result.get("evidence"))
    elif agent_result and agent_result.get("evidence"):
        evidence = normalize_evidence(agent_result["evidence"])
    else:
        evidence = normalize_evidence(await retrieve_fact_checks(claim_text))

    local = calculate_veracity_score(
        final_text,
        source_url or "",
        evidence,
        image_mismatch_score=_image_mismatch(image_analysis),
    )
    metrics = local["metrics"]

    if submitted:
        raw = agent_result.get("verdict_data") or {}
        verdict = raw.get("verdict") if raw.get("verdict") in ALLOWED_VERDICTS else "Uncertain"
        overall_risk = _clamp_percent(raw.get("overall_risk"), local["overall_risk"])
        confidence = _clamp_percent(raw.get("confidence"), local["confidence"])
        explanation = str(raw.get("explanation") or "").strip() or (
            "The agent did not provide an explanation."
        )
        highlights = normalize_highlights(raw.get("highlights"))
        weights = None
        mode = "agent"
    else:
        if agent_result is not None and agent_note is None:
            agent_note = (
                "The Groq agent did not submit a verdict. This score is from the local heuristic."
            )
        verdict = local["verdict"]
        overall_risk = local["overall_risk"]
        confidence = local["confidence"]
        explained = generate_explanation_and_highlights(
            final_text, verdict, metrics, evidence
        )
        explanation = explained.get("explanation") or "No explanation available."
        if agent_note:
            explanation = f"{agent_note} {explanation}"
        elif not GEMINI_API_KEY:
            explanation = f"Scored by the local heuristic. {explanation}"
        highlights = normalize_highlights(explained.get("highlights"))
        weights = local.get("weights")
        mode = "local_heuristic"

    tool_domain = (agent_result or {}).get("domain_analysis")
    if tool_domain and tool_domain.get("status") == "complete":
        domain_analysis = tool_domain
    else:
        domain_analysis = {
            "score": metrics.get("domain_credibility"),
            "status": "lookup_table",
            "features": {"domain": domain_name} if domain_name else {},
        }

    post_id = persist_analysis(
        final_text=final_text,
        claim_text=claim_text,
        source_url=source_url,
        domain_name=domain_name,
        verdict=verdict,
        confidence=confidence,
        overall_risk=overall_risk,
        explanation=explanation,
        metrics=metrics,
        evidence=evidence,
        highlights=highlights,
        image_analysis=image_analysis,
    )
    stored = _load_post(post_id) if post_id else None
    viral = calculate_viral_propagation_risk({
        "overall_risk": overall_risk,
        "confidence": confidence,
        "metrics": metrics,
    })

    return {
        "id": stored["id"] if stored else None,
        "text": stored["text"] if stored else final_text,
        "claim_text": stored["claim_text"] if stored else claim_text,
        "url": stored["url"] if stored else source_url,
        "domain": stored["domain"] if stored else domain_name,
        "verdict": stored["verdict"] if stored else verdict,
        "confidence": stored["confidence"] if stored else confidence,
        "overall_risk": stored["overall_risk"] if stored else overall_risk,
        "viral_propagation_risk": viral,
        "explanation": stored["explanation"] if stored else explanation,
        "timestamp": stored["timestamp"] if stored else None,
        "cluster_id": stored["cluster_id"] if stored else None,
        "evidence": evidence,
        "highlights": highlights,
        "image_analysis": image_analysis,
        "domain_analysis": domain_analysis,
        "analysis_mode": mode,
        "metrics": metrics,
        "weights": weights,
        "evidence_note": evidence_note(evidence),
    }
