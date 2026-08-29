import os
from typing import Literal, TypedDict

from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from models import make_audit_entry, append_audit_entry

load_dotenv()

AGENT_ID = "churn-risk-agent"
CONFIDENCE_THRESHOLD = 0.85
HIGH_RISK_ACTIONS = {"increase_credit_limit"}


class GraphState(TypedDict):
    customer_id: str
    customer_profile: str
    proposed_action: str
    confidence_score: float
    reasoning: str
    human_decision: str | None
    reviewer_id: str | None
    final_status: str | None


MOCK_CUSTOMERS = {
    "CUST001": (
        "Tenure: 4 years. Total Operating Income (TOI): moderate. "
        "Recent complaints: 1 minor billing question. "
        "Churn probability: low (0.15). No unusual account activity."
    ),
    "CUST002": (
        "Tenure: 6 months. Total Operating Income (TOI): high. "
        "Recent complaints: 3 in the last 30 days about competitor offers. "
        "Churn probability: high (0.78). Customer has strong credit history."
    ),
    "CUST003": (
        "Tenure: 2 years. Total Operating Income (TOI): low. "
        "Recent complaints: none. Churn probability: borderline (0.55). "
        "Mixed signals: reduced usage last month but no explicit complaints."
    ),
}


class AgentDecision(BaseModel):
    proposed_action: Literal["send_email", "increase_credit_limit"] = Field(
        description="The single action the agent recommends taking for this customer."
    )
    confidence_score: float = Field(
        ge=0.0, le=1.0, description="Agent's confidence in this recommendation, 0.0 to 1.0."
    )
    reasoning: str = Field(description="Short explanation for why this action was chosen.")


_llm = None


def get_llm():
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    return _llm


PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a churn-risk retention agent for a bank. Given a customer profile, "
            "decide the single best retention action: 'send_email' (low-risk, informational "
            "outreach) or 'increase_credit_limit' (high-risk, financial action). "
            "Provide a confidence_score between 0.0 and 1.0 reflecting how confident you are "
            "in this recommendation, and a short reasoning.",
        ),
        ("human", "Customer ID: {customer_id}\nProfile: {profile}"),
    ]
)


def evaluate_customer(state: GraphState) -> dict:
    profile = state.get("customer_profile") or MOCK_CUSTOMERS.get(
        state["customer_id"], "No profile available."
    )
    structured_llm = get_llm().with_structured_output(AgentDecision)
    chain = PROMPT | structured_llm
    decision: AgentDecision = chain.invoke(
        {"customer_id": state["customer_id"], "profile": profile}
    )
    return {
        "customer_profile": profile,
        "proposed_action": decision.proposed_action,
        "confidence_score": decision.confidence_score,
        "reasoning": decision.reasoning,
    }


def route_action(state: GraphState) -> Literal["execute_high_risk_action", "execute_low_risk_action"]:
    # Rule 1 - Policy Override: hard-coded high-risk actions always require human review,
    # regardless of confidence.
    if state["proposed_action"] in HIGH_RISK_ACTIONS:
        return "execute_high_risk_action"

    # Rule 2 - Auto-Execute: sufficiently confident low-risk actions go straight through.
    if state["confidence_score"] >= CONFIDENCE_THRESHOLD:
        return "execute_low_risk_action"

    # Rule 3 - Escalate: low confidence forces human review even for low-risk actions.
    return "execute_high_risk_action"


def execute_low_risk_action(state: GraphState) -> dict:
    entry = make_audit_entry(
        agent_id=AGENT_ID,
        action=state["proposed_action"],
        confidence=state["confidence_score"],
        reviewer_id="system_auto",
        decision="auto_execute",
    )
    append_audit_entry(entry)
    return {"final_status": f"auto-executed: {state['proposed_action']}"}


def execute_high_risk_action(state: GraphState) -> dict:
    """Runs only after the graph resumes from the interrupt with a human_decision set."""
    decision = state.get("human_decision")
    reviewer_id = state.get("reviewer_id") or "unknown_reviewer"

    if decision == "approve":
        status = f"executed: {state['proposed_action']}"
    elif decision == "edit":
        status = f"executed (edited): {state['proposed_action']}"
    elif decision == "reject":
        status = "aborted: action rejected by reviewer"
    else:
        status = "pending: awaiting human decision"

    if decision in ("approve", "edit", "reject"):
        entry = make_audit_entry(
            agent_id=AGENT_ID,
            action=state["proposed_action"],
            confidence=state["confidence_score"],
            reviewer_id=reviewer_id,
            decision=decision,
        )
        append_audit_entry(entry)

    return {"final_status": status}


def build_graph():
    builder = StateGraph(GraphState)

    builder.add_node("evaluate_customer", evaluate_customer)
    builder.add_node("execute_low_risk_action", execute_low_risk_action)
    builder.add_node("execute_high_risk_action", execute_high_risk_action)

    builder.set_entry_point("evaluate_customer")

    builder.add_conditional_edges(
        "evaluate_customer",
        route_action,
        {
            "execute_high_risk_action": "execute_high_risk_action",
            "execute_low_risk_action": "execute_low_risk_action",
        },
    )

    builder.add_edge("execute_low_risk_action", END)
    builder.add_edge("execute_high_risk_action", END)

    memory = MemorySaver()

    graph = builder.compile(
        checkpointer=memory,
        interrupt_before=["execute_high_risk_action"],
    )
    return graph
