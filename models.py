import json
import os
from datetime import datetime, timezone

from pydantic import BaseModel

AUDIT_LOG_PATH = os.path.join(os.path.dirname(__file__), "audit_log.json")


class AuditEntry(BaseModel):
    timestamp: str
    agent_id: str
    action: str
    confidence: float
    reviewer_id: str
    decision: str


def append_audit_entry(entry: AuditEntry, path: str = AUDIT_LOG_PATH) -> None:
    """Append one AuditEntry to the JSON audit trail without losing history."""
    entries = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if content:
                entries = json.loads(content)

    entries.append(json.loads(entry.model_dump_json()))

    with open(path, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)


def make_audit_entry(
    agent_id: str,
    action: str,
    confidence: float,
    reviewer_id: str,
    decision: str,
) -> AuditEntry:
    return AuditEntry(
        timestamp=datetime.now(timezone.utc).isoformat(),
        agent_id=agent_id,
        action=action,
        confidence=confidence,
        reviewer_id=reviewer_id,
        decision=decision,
    )
