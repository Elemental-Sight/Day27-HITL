# Reflection Questions — Lab 27 (HITL Agent)

## Câu 1 — `interrupt_before` hay `interrupt_after`?

Dùng **`interrupt_after`**, đặt sau node generate email (không phải trước một routing
node). Con người cần nội dung email đã tồn tại để rewrite; `interrupt_before` một
node routing sẽ dừng graph trước khi nội dung được tạo ra, không có gì để sửa.

Quy tắc chung:
- `interrupt_before` → chặn một **hành động sắp xảy ra** (ví dụ
  `execute_high_risk_action` trong bài này — hành động chưa chạy, chặn đúng lúc).
- `interrupt_after` → cho con người **chỉnh sửa output vừa được tạo** trước khi nó
  trôi tiếp sang bước kế tiếp.

## Câu 2 — Alert fatigue (500 send_email/ngày kẹt ở confidence 0.82)

- **Kiến trúc**: threshold không nên là một hằng số dùng chung cho mọi action.
  `send_email` là action low-risk/reversible nên có thể dùng threshold thấp hơn
  (ví dụ 0.70) riêng cho nó, giữ 0.85 cho các action tác động lớn hơn.
- **UX**: batch review — gom các pending action cùng loại/cùng khoảng confidence
  thành một danh sách để reviewer bulk-approve thay vì duyệt từng cái.
- **Calibration liên tục**: nếu agent liên tục kẹt ở 0.82 cho cùng một dạng tình
  huống, đó là dấu hiệu threshold đặt sai chỗ. Theo dõi tỷ lệ human đồng ý với đề
  xuất của agent ở từng mức confidence; nếu tỷ lệ đồng ý rất cao ngay dưới ngưỡng,
  nên hạ ngưỡng thay vì tiếp tục ép review.

## Câu 3 — Vì sao không nên chỉ dựa vào self-reported confidence?

Confidence do LLM tự báo **không phải xác suất đã calibrate** — nó phản ánh cách
model diễn đạt ngôn ngữ, không phản ánh độ chính xác của dữ kiện nó dùng để suy
luận. Model có thể "tự tin nói sai" (confidence cao đi kèm hallucination), đúng như
trường hợp mô tả: báo 0.95 nhưng sai về thu nhập thực tế của khách hàng. Nếu hệ
thống chỉ tin con số này, hard rule là lớp phòng vệ duy nhất còn lại — đây chính là
lý do bài Lab đặt Hard Rule đứng trên confidence (`increase_credit_limit` luôn phải
human review bất kể agent báo 0.99).

Cách calibrate trước khi đưa vào `route_action`:

1. **Grounding check** — đối chiếu số liệu agent dùng (thu nhập, TOI...) với dữ
   liệu nguồn thực trước khi tin reasoning; nếu lệch, hạ confidence hoặc buộc
   review bất kể agent tự báo gì.
2. **Calibration thống kê** — theo dõi lịch sử: với mỗi mức confidence agent báo,
   so sánh với tỷ lệ human thực sự approve. Nếu 0.95 chỉ tương ứng ~60% được
   approve, áp một hệ số điều chỉnh (Platt scaling/temperature scaling) lên
   confidence trước khi routing.
3. **Ensemble/cross-check** — dùng thêm một model độc lập hoặc rule-based
   validator tính lại confidence, lấy giá trị nhỏ hơn giữa hai nguồn thay vì tin
   riêng con số LLM tự chấm.
