import asyncio
import json
import logging
import operator
from typing import Annotated, Any, Dict, Sequence, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph

from backend.config import GROQ_API_KEY, GROQ_MODEL
from backend.services.domain_reputation import analyze_domain_reputation
from backend.services.retriever import retrieve_fact_checks

logger = logging.getLogger("emews.agent")


class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], operator.add]
    claim: str
    loops: int
    final_result: Dict[str, Any]


_llm_with_tools = None


def get_tools():
    return [
        {
            "name": "fact_check_search",
            "description": "Searches the Google Fact Check API, or a small bundled index when no API key is set.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "The search query"}
                },
                "required": ["query"],
            },
        },
        {
            "name": "web_search",
            "description": "Searches DuckDuckGo for general web results. Use this if fact checks are insufficient.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "The search query"}
                },
                "required": ["query"],
            },
        },
        {
            "name": "check_domain_reputation",
            "description": "Checks the credibility and safety of a given source URL. Call this if a URL is provided.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "The URL to check"}
                },
                "required": ["url"],
            },
        },
        {
            "name": "submit_verdict",
            "description": "Submits the final verdict and explanation. Call this ONLY when you have enough evidence.",
            "parameters": {
                "type": "object",
                "properties": {
                    "verdict": {
                        "type": "string",
                        "enum": ["Likely True", "Suspicious", "Likely False", "Uncertain"],
                    },
                    "overall_risk": {"type": "number", "description": "Risk score from 0 to 100"},
                    "confidence": {"type": "number", "description": "Confidence score from 0 to 100"},
                    "explanation": {
                        "type": "string",
                        "description": "Detailed explanation of why this verdict was reached",
                    },
                    "highlights": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "phrase": {"type": "string"},
                                "category": {"type": "string"},
                            },
                        },
                    },
                },
                "required": ["verdict", "overall_risk", "confidence", "explanation", "highlights"],
            },
        },
    ]


def get_llm_with_tools():
    """Build the Groq client on first use so importing this module needs no API key."""
    global _llm_with_tools
    if _llm_with_tools is None:
        if not GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not configured")
        llm = ChatGroq(model=GROQ_MODEL, groq_api_key=GROQ_API_KEY, temperature=0.2)
        _llm_with_tools = llm.bind_tools(get_tools())
    return _llm_with_tools


async def agent_node(state: AgentState):
    messages = state.get("messages", [])
    claim = state.get("claim", "")
    loops = state.get("loops", 0)

    if not messages:
        sys_msg = SystemMessage(content=(
            "You are an expert misinformation investigator. "
            "Your task is to verify the following claim by gathering evidence using your tools. "
            "1. Use `fact_check_search` to find existing fact-checks.\n"
            "2. If needed, use `web_search` to find broader context.\n"
            "3. If a Source URL is provided, you MUST use `check_domain_reputation` to evaluate its credibility.\n"
            "4. Synthesize the evidence and use `submit_verdict` to return your final analysis.\n"
            "Do NOT use submit_verdict until you have searched for evidence and checked domain reputation if applicable. "
            "If evidence is thin, submit Uncertain rather than guessing that the claim is false."
        ))
        human_msg = HumanMessage(content=f"Investigate this claim context:\n{claim}")
        messages = [sys_msg, human_msg]

    response = await get_llm_with_tools().ainvoke(messages)
    return {"messages": [response], "loops": loops + 1}


async def tool_node(state: AgentState):
    messages = state["messages"]
    last_message = messages[-1]

    tool_messages = []
    final_result = state.get("final_result", None)

    if isinstance(last_message, AIMessage) and getattr(last_message, "tool_calls", None):
        # One tool per turn keeps the provider payload valid.
        if len(last_message.tool_calls) > 1:
            last_message.tool_calls = [last_message.tool_calls[0]]

        tool_call = last_message.tool_calls[0]
        name = tool_call["name"]
        args = tool_call["args"]
        tool_call_id = tool_call["id"]

        if name == "submit_verdict":
            final_result = args
            tool_messages.append(ToolMessage(content="Verdict submitted.", name=name, tool_call_id=tool_call_id))
        elif name == "fact_check_search":
            res = await retrieve_fact_checks(args.get("query", ""))
            tool_messages.append(ToolMessage(content=json.dumps(res), name=name, tool_call_id=tool_call_id))
        elif name == "web_search":
            def do_search():
                try:
                    from duckduckgo_search import DDGS

                    return DDGS().text(args.get("query", ""), max_results=3)
                except Exception as exc:
                    return [{"error": str(exc)}]

            res = await asyncio.to_thread(do_search)
            tool_messages.append(ToolMessage(content=json.dumps(res), name=name, tool_call_id=tool_call_id))
        elif name == "check_domain_reputation":
            url = args.get("url", "")
            res = await analyze_domain_reputation(url)
            tool_messages.append(ToolMessage(content=json.dumps(res), name=name, tool_call_id=tool_call_id))

    return {"messages": tool_messages, "final_result": final_result}


def should_continue(state: AgentState) -> str:
    messages = state["messages"]
    last_message = messages[-1]

    if state.get("final_result"):
        return "end"
    if state.get("loops", 0) > 4:
        return "end"
    if isinstance(last_message, AIMessage) and not getattr(last_message, "tool_calls", None):
        return "end"
    return "continue"


workflow = StateGraph(AgentState)
workflow.add_node("agent", agent_node)
workflow.add_node("tools", tool_node)
workflow.set_entry_point("agent")
workflow.add_conditional_edges(
    "agent",
    should_continue,
    {"continue": "tools", "end": END},
)
workflow.add_edge("tools", "agent")
compiled_agent = workflow.compile()


def _evidence_from_state(messages) -> list:
    evidence = []
    for msg in messages:
        if getattr(msg, "type", "") != "tool" or msg.name not in {"fact_check_search", "web_search"}:
            continue
        try:
            data = json.loads(msg.content)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(data, list):
            continue
        evidence_type = "fact-check" if msg.name == "fact_check_search" else "web-search"
        for item in data:
            if not isinstance(item, dict) or "error" in item:
                continue
            evidence.append({
                "title": item.get("title") or "Search Result",
                "snippet": item.get("snippet") or item.get("body") or "",
                "url": item.get("url") or item.get("href") or "",
                "source": item.get("source") or "Web Search",
                "type": evidence_type,
                "similarity_score": item.get("similarity_score", 0.0),
                "rating": item.get("rating") or "",
                "retrieval": item.get("retrieval") or "",
            })
    return evidence


def _domain_from_state(messages):
    for msg in messages:
        if getattr(msg, "type", "") == "tool" and msg.name == "check_domain_reputation":
            try:
                data = json.loads(msg.content)
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(data, dict):
                return data
    return None


async def run_agentic_analysis(
    claim_text: str,
    source_url: str = None,
    final_text: str = None,
    domain_name: str = None,
    image_analysis: dict = None,
):
    """Run the LangGraph agent. Persistence is handled by services.analysis."""
    context = claim_text
    if source_url:
        context += f"\nSource URL: {source_url}"
    if domain_name:
        context += f"\nDomain: {domain_name}"
    if final_text and final_text != claim_text:
        context += f"\nFull text:\n{final_text[:2000]}"
    if image_analysis:
        context += "\nImage analysis:\n" + json.dumps(image_analysis)[:1500]

    final_state = await compiled_agent.ainvoke({
        "claim": context,
        "messages": [],
        "loops": 0,
        "final_result": None,
    })
    result = final_state.get("final_result")
    logger.info("Agent finished submitted=%s", bool(result))
    return {
        "submitted": bool(result),
        "verdict_data": result,
        "evidence": _evidence_from_state(final_state.get("messages") or []),
        "domain_analysis": _domain_from_state(final_state.get("messages") or []),
    }
