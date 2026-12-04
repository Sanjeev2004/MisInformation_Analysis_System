# tests/e2e/run_backend.py
import json
import os
import sys
import tempfile

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

# Exercise the agent code path with the stub below, and keep the suite off the dev database.
os.environ["EMEWS_FORCE_AGENT"] = "1"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ.setdefault(
    "EMEWS_DB_PATH",
    os.path.join(tempfile.mkdtemp(prefix="emews-e2e-"), "e2e.db"),
)

# Intercept and mock the Gemini client and LangGraph agent before starting FastAPI uvicorn
import backend.services.claim_extractor as claim_extractor_module
claim_extractor_module.get_gemini_client = lambda: None

import backend.services.agent as agent_module

async def mock_ainvoke(state, *args, **kwargs):
    claim = state.get("claim", "").lower()
    
    from langchain_core.messages import AIMessage, ToolMessage
    
    verdict = "Uncertain"
    overall_risk = 50.0
    confidence = 50.0
    explanation = "No conclusive evidence found."
    highlights = []
    evidence_data = []
    
    if "silver" in claim or "bleach" in claim:
        verdict = "Likely False"
        overall_risk = 95.0
        confidence = 90.0
        explanation = "Drinking bleach or silver is highly toxic and does not cure any virus according to official medical sources."
        highlights = [{"phrase": "drinking bleach", "category": "sensational"}]
        evidence_data = [{
            "title": "FDA warning on bleach cure",
            "snippet": "FDA warns consumers not to drink bleach or miracle mineral solution.",
            "url": "https://www.fda.gov/consumers/warning-bleach",
            "source": "FDA",
            "similarity_score": 0.95
        }]
    elif "5g" in claim or "coronavirus" in claim:
        verdict = "Likely False"
        overall_risk = 85.0
        confidence = 90.0
        explanation = "5G network signals are electromagnetic waves and cannot transmit biological viruses like coronavirus."
        highlights = [{"phrase": "spread coronavirus", "category": "sensational"}]
        evidence_data = [{
            "title": "WHO 5G mythbuster",
            "snippet": "Viruses cannot travel on radio waves or mobile networks. 5G is not spreading COVID-19.",
            "url": "https://www.who.int/emergencies/diseases/novel-coronavirus-2019/advice-for-public/myth-busters",
            "source": "WHO",
            "similarity_score": 0.92
        }]
    elif "flat" in claim or "nasa" in claim:
        verdict = "Likely False"
        overall_risk = 90.0
        confidence = 95.0
        explanation = "The earth is scientifically proven to be an oblate spheroid, and space images are verified by physics."
        highlights = [{"phrase": "flat earth", "category": "fallacy"}]
        evidence_data = [{
            "title": "NASA Science",
            "snippet": "Earth observations show spherical geometry.",
            "url": "https://science.nasa.gov/earth",
            "source": "NASA",
            "similarity_score": 0.88
        }]
    elif "coding camp" in claim or "library" in claim:
        verdict = "Likely True"
        overall_risk = 10.0
        confidence = 80.0
        explanation = "This appears to be a standard community event announcement with no hallmarks of misinformation."
        highlights = []
        evidence_data = []
    
    mock_messages = [
        AIMessage(content="Let me check fact check searches and domain reputation."),
        ToolMessage(content=json.dumps(evidence_data), name="fact_check_search", tool_call_id="call_1"),
        AIMessage(content="I have compiled the verdict."),
    ]
    
    final_result = {
        "verdict": verdict,
        "overall_risk": overall_risk,
        "confidence": confidence,
        "explanation": explanation,
        "highlights": highlights
    }
    
    return {
        "claim": state["claim"],
        "messages": mock_messages,
        "loops": 1,
        "final_result": final_result
    }

# Inject mock ainvoke into compiled_agent
agent_module.compiled_agent.ainvoke = mock_ainvoke

# Import and start the app
import uvicorn
from backend.main import app

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8080, log_level="info")
