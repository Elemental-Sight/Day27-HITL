import json
import os
import uuid

import pandas as pd
import streamlit as st

from graph import HIGH_RISK_ACTIONS, MOCK_CUSTOMERS, build_graph

st.set_page_config(page_title="Churn Risk HITL", layout="wide", page_icon="🛡️")

st.markdown(
    """
    <style>
    .block-container {padding-top: 2rem; padding-bottom: 3rem;}
    .action-card {
        border: 1px solid rgba(128,128,128,0.3);
        border-radius: 12px;
        padding: 1.25rem 1.5rem;
        background: rgba(255, 200, 0, 0.06);
    }
    .action-card.high-risk {
        border-color: rgba(220, 50, 50, 0.5);
        background: rgba(220, 50, 50, 0.06);
    }
    .risk-badge {
        display: inline-block;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        letter-spacing: 0.02em;
    }
    .risk-badge.high {background: rgba(220,50,50,0.15); color: #d43232;}
    .risk-badge.low {background: rgba(40,160,90,0.15); color: #1f9d55;}
    .decision-approve {color: #1f9d55; font-weight: 600;}
    .decision-reject {color: #d43232; font-weight: 600;}
    .decision-edit {color: #c98a12; font-weight: 600;}
    .decision-auto_execute {color: #6b7280; font-weight: 600;}
    </style>
    """,
    unsafe_allow_html=True,
)

if "graph" not in st.session_state:
    st.session_state.graph = build_graph()
if "thread_id" not in st.session_state:
    st.session_state.thread_id = None

graph = st.session_state.graph
ACTIONS = ["send_email", "increase_credit_limit"]
AUDIT_PATH = os.path.join(os.path.dirname(__file__), "audit_log.json")


def config_for(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def get_pending_state():
    if not st.session_state.thread_id:
        return None
    snapshot = graph.get_state(config_for(st.session_state.thread_id))
    if snapshot is None or not snapshot.values:
        return None
    if snapshot.next and "execute_high_risk_action" in snapshot.next:
        return snapshot
    return None


def load_audit_entries():
    if not os.path.exists(AUDIT_PATH):
        return []
    with open(AUDIT_PATH, "r", encoding="utf-8") as f:
        content = f.read().strip()
    return json.loads(content) if content else []


st.title("🛡️ Churn Risk Agent — Human-in-the-Loop")
st.caption("Agent đề xuất hành động → routing theo hard rule & confidence → human duyệt khi cần → audit trail.")

left, right = st.columns([1, 1.4], gap="large")

# ---------------------------------------------------------------- LEFT: run
with left:
    st.subheader("1️⃣ Run evaluation")
    customer_id = st.selectbox("Customer", list(MOCK_CUSTOMERS.keys()))
    with st.container(border=True):
        st.markdown(f"**Profile — {customer_id}**")
        st.caption(MOCK_CUSTOMERS[customer_id])

    if st.button("▶️ Evaluate customer", type="primary", width='stretch'):
        thread_id = str(uuid.uuid4())
        st.session_state.thread_id = thread_id
        cfg = config_for(thread_id)
        with st.spinner("Agent is reasoning..."):
            graph.invoke({"customer_id": customer_id, "human_decision": None}, cfg)
        st.rerun()

    st.divider()
    st.subheader("2️⃣ Pending review")

    pending = get_pending_state()

    if pending is None:
        st.info("Không có action nào đang chờ human review.")
        if st.session_state.thread_id:
            snapshot = graph.get_state(config_for(st.session_state.thread_id))
            if snapshot and snapshot.values.get("final_status"):
                status = snapshot.values["final_status"]
                if status.startswith("auto-executed") or status.startswith("executed"):
                    st.success(f"✅ Last outcome: {status}")
                elif status.startswith("aborted"):
                    st.warning(f"🚫 Last outcome: {status}")
                else:
                    st.write(f"Last outcome: {status}")
    else:
        values = pending.values
        is_high_risk = values["proposed_action"] in HIGH_RISK_ACTIONS
        risk_class = "high-risk" if is_high_risk else ""
        badge_class = "high" if is_high_risk else "low"
        badge_label = "HIGH RISK — POLICY OVERRIDE" if is_high_risk else "LOW CONFIDENCE — ESCALATED"

        st.markdown(
            f"""
            <div class="action-card {risk_class}">
                <span class="risk-badge {badge_class}">{badge_label}</span>
                <h4 style="margin:0.5rem 0 0.2rem 0;">{values['customer_id']}</h4>
                <p style="margin:0;font-size:1.1rem;">
                    Proposed action: <code>{values['proposed_action']}</code>
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("**Confidence**")
        st.progress(values["confidence_score"], text=f"{values['confidence_score']:.0%}")

        with st.expander("Agent reasoning", expanded=True):
            st.write(values["reasoning"])

        reviewer_id = st.text_input("Reviewer ID", value="operator_01")

        edited_action = None
        if st.checkbox("✏️ Edit action before deciding"):
            edited_action = st.selectbox(
                "New action", ACTIONS, index=ACTIONS.index(values["proposed_action"])
            )

        cfg = config_for(st.session_state.thread_id)
        c1, c2, c3 = st.columns(3)

        if c1.button("✅ Approve", width='stretch'):
            graph.update_state(cfg, {"human_decision": "approve", "reviewer_id": reviewer_id})
            graph.invoke(None, cfg)
            st.rerun()

        if c2.button("❌ Reject", width='stretch'):
            graph.update_state(cfg, {"human_decision": "reject", "reviewer_id": reviewer_id})
            graph.invoke(None, cfg)
            st.rerun()

        if c3.button("📝 Edit & Approve", width='stretch'):
            update = {"human_decision": "edit", "reviewer_id": reviewer_id}
            if edited_action:
                update["proposed_action"] = edited_action
            graph.update_state(cfg, update)
            graph.invoke(None, cfg)
            st.rerun()

# ---------------------------------------------------------------- RIGHT: audit
with right:
    st.subheader("3️⃣ Audit trail")
    entries = load_audit_entries()

    if not entries:
        st.caption("Chưa có audit entry nào.")
    else:
        df = pd.DataFrame(entries)

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total decisions", len(df))
        m2.metric("Approved", int((df["decision"] == "approve").sum()))
        m3.metric("Rejected", int((df["decision"] == "reject").sum()))
        m4.metric("Auto-executed", int((df["decision"] == "auto_execute").sum()))

        st.markdown("**Decisions by type**")
        st.bar_chart(df["decision"].value_counts())

        st.markdown("**Full log** (mới nhất trước)")
        df_display = df.sort_values("timestamp", ascending=False).reset_index(drop=True)
        st.dataframe(
            df_display,
            width='stretch',
            column_config={
                "confidence": st.column_config.ProgressColumn(
                    "confidence", min_value=0.0, max_value=1.0, format="%.2f"
                ),
            },
        )
