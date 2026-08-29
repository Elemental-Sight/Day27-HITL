# Lab 27 — Churn Risk Agent (Human-in-the-Loop)

**Học viên:** DAY27-2A202602011-DuongVanDuy

LangGraph workflow đánh giá churn risk của khách hàng, kết hợp agent reasoning,
confidence routing, hard policy rules, human approval qua Streamlit, và audit
logging.

## Cấu trúc project

- `graph.py` — `GraphState`, mock customer data, `evaluate_customer`,
  `route_action`, `execute_low_risk_action`, `execute_high_risk_action`, và
  `build_graph()` compile với `MemorySaver` + `interrupt_before`.
- `models.py` — `AuditEntry` (Pydantic) + `append_audit_entry` (append-only).
- `app.py` — Streamlit UI: chạy đánh giá, xem pending action, Approve / Reject /
  Edit, xem audit trail.
- `audit_log.json` — audit trail, tạo/ghi tự động khi chạy.
- `REFLECTION.md` — trả lời 3 câu hỏi phản tư của bài Lab.
- `.env.example` — mẫu biến môi trường (không chứa key thật).

## 1. Cài dependency

```bash
pip install -r requirements.txt
```

## 2. Cấu hình API key

```bash
cp .env.example .env
```

Mở `.env` và điền `OPENAI_API_KEY=sk-...` của bạn. File `.env` đã được thêm vào
`.gitignore`, không bao giờ commit lên GitHub.

## 3. Chạy LangGraph workflow

Workflow được gọi từ `graph.py` qua `build_graph()`, trả về một compiled graph
LangGraph. Mỗi lần đánh giá một khách hàng cần một `thread_id` riêng (dùng để
`MemorySaver` lưu/khôi phục state):

```python
from graph import build_graph

graph = build_graph()
config = {"configurable": {"thread_id": "some-unique-id"}}

result = graph.invoke({"customer_id": "CUST002", "human_decision": None}, config)
```

Nếu action được route sang `execute_high_risk_action`, graph sẽ dừng tại đó
(interrupt) và chờ human quyết định qua `graph.update_state(...)` +
`graph.invoke(None, config)` để resume — xem chi tiết trong `app.py`.

## 4. Chạy Streamlit UI

```bash
streamlit run app.py
```

Mở trình duyệt tại `http://localhost:8501`.

## Confidence threshold

`CONFIDENCE_THRESHOLD = 0.85` (định nghĩa trong `graph.py`). Action low-risk chỉ
được auto-execute khi `confidence_score >= 0.85`.

## Hard policy rule

`increase_credit_limit` luôn được coi là **high-risk** và **luôn bị route sang
human review**, bất kể `confidence_score` cao đến đâu (kể cả 0.99). Rule này có
độ ưu tiên cao nhất, được kiểm tra trước cả confidence threshold, trong
`route_action()`:

1. **Policy Override** — action nằm trong `HIGH_RISK_ACTIONS` → luôn human review.
2. **Auto-Execute** — action low-risk và `confidence_score >= 0.85` → tự động chạy.
3. **Escalate** — action low-risk nhưng `confidence_score < 0.85` → vẫn phải human
   review.

## Cách Approve, Reject, Edit hoạt động

Khi graph đang ở trạng thái pending (dừng trước `execute_high_risk_action`),
Streamlit hiển thị proposed action, confidence, reasoning và 3 nút:

- **Approve** — `graph.update_state(config, {"human_decision": "approve", ...})`
  rồi `graph.invoke(None, config)` để resume; `execute_high_risk_action` sẽ thực
  thi action đề xuất nguyên bản.
- **Reject** — tương tự nhưng `human_decision = "reject"`; action bị abort, không
  có gì được thực thi.
- **Edit** — reviewer chọn action mới trong dropdown trước khi bấm "Edit &
  Approve"; `proposed_action` trong state được ghi đè bằng giá trị đã sửa,
  `human_decision = "edit"`, sau đó resume và thực thi action đã chỉnh sửa.

Trong cả 3 trường hợp, một `AuditEntry` được tạo và ghi vào audit log.

## Audit log lưu ở đâu

`audit_log.json` ở thư mục gốc project (`day27-hitl/audit_log.json`). Mỗi lần có
quyết định (auto-execute, approve, reject, edit) một entry mới được append vào
mảng JSON hiện có — không ghi đè lịch sử cũ. Streamlit UI đọc trực tiếp file này
để hiển thị bảng audit trail và thống kê.

Mỗi entry gồm: `timestamp`, `agent_id`, `action`, `confidence`, `reviewer_id`,
`decision`.

## Mock customers (để test)

- `CUST001` — churn thấp → thường ra `send_email`, confidence cao → auto-execute.
- `CUST002` — churn cao → thường ra `increase_credit_limit` → luôn bị chặn (Policy
  Override) dù confidence cao.
- `CUST003` — churn borderline → dùng để test case escalate do confidence thấp.
