# AI Trend & Blog Intelligence v3.3.0
## Completion Priority & Deterministic Release Engine

Baseline: v3.2.9, SHA-256 `531003c9dc8c3323c6b584722c79a47f8974c5b34d063e9e75bde754cceeed4e`. Incident: run `52897528180-1` ngày 31/12/2026. Báo cáo có 100 request, 92 transport successes, 1.086.655 token, 0 ready, 2 ứng viên được đưa vào queue nhưng không được phục hồi. DeepSeek 93 điểm thiếu 1 gate, Niels 94 điểm thiếu unit và SEO, Caveman 90 điểm vẫn có negative risk, n8n bị gián đoạn provider. Không sử dụng nội dung bản thảo của incident như bài viết thật.

## 1. Điều phối

`src/current_completion.py` sử dụng `priority_work_items()` thay cho vòng lặp hai pha. Tại mỗi lần dispatch, nếu chưa đạt `max_articles`, xem xét queue trước fresh candidate. Queue chỉ chứa các snapshot được tạo trong cùng run. Các ứng viên có lỗi hồ sơ audit được ưu tiên; lỗi nội dung thật chỉ có thể hoàn thành bằng bản vá có kiểm chứng. Duplicate bài viết được phân loại theo kết quả dedup chính xác, không loại ứng viên chỉ vì lỗi hồ sơ chứa chữ duplicate. Khi provider ngắt ứng viên và queue còn việc, đóng admission cho fresh, kiểm tra khả năng hoàn thiện queue theo provider và deadline. Nếu không còn khả năng, ghi lý do, không ép request hoặc ép xuất. `src/main.py` phục hồi hồ sơ trên digest hiện tại trước, chỉ quay lại semantic repair nếu phát hiện lỗi nội dung cần sửa.

## 2. Quota, recovery budget và runtime

`src/ai.py`: giới hạn hiện có 480 giây/run, 240 giây/ứng viên. Fresh được dùng tối đa 360 giây tổng cộng; 120 giây còn lại dành cho completion. Đây là lựa chọn mặc định của DEV để bảo vệ công việc gần hoàn thành, không tăng tổng wait budget. Các lượt wait được phân loại local rate window, shared rate window, provider recovery, candidate switch. Admission kiểm tra deadline, model eligibility, cooldown và wait capacity; ledger headroom là upper bound, không có API quota live. Giữ mọi guard RPM, TPM, RPD, model availability, 429 và invalid request. Không reset state, không kéo dài runner deadline. Admission chưa phải dự báo chính xác số request cần cho cả bài.

## 3. Strict audit, SEO, claim mapping

`src/audit_anchors.py`: registry nguồn/anchor được giới hạn đúng request, cặp `@gs` gắn gate ID, source ID và đoạn trích thật. Không tự thay bằng chứng hoặc verdict. Retry loại tham chiếu chưa phân giải khỏi invalid record; lưu registry trong checkpoint và lý do thất bại. `src/strict_release.py` khi gate thiếu grounded source anchor, gửi riêng gate và lựa chọn bằng chứng. Nếu vẫn thiếu, fail closed. Tách subject registry (có mặt trong bản thảo) khỏi entity registry (bản thảo hoặc nguồn). Retry SEO tập trung subject nếu chỉ lỗi scope; vẫn kiểm tra toàn schema. Exact missing span cùng unit ID và vị trí ký tự được cung cấp khi unit thiếu claim; vẫn yêu cầu reviewer đánh giá unit trong ngữ cảnh, không hạ chuẩn hoặc tự phân loại thành editorial. `prompts/strict_release.md` mô tả hợp đồng mới.

## 4. Workflow và semantic repair

`src/workflow_format.py`, `src/evidence_ids.py`, `src/local_completion.py`: chuẩn hóa URL literal đã được validator chấp nhận về mặt ngữ cảnh/nguồn bằng backtick trong trường prose. Không sửa prompt hoặc command, không sửa đích URL, không chấp nhận URL ngoài policy, không chạy code. `src/semantic_completion.py`: không nhận bản vá giữ nguyên đoạn có nhận định contradicted được nhắm tới; sửa phải thực chất và được đánh giá lại độc lập.

## 5. Risk records và payload

`src/risk_completion.py`: reuse trong cùng run theo policy, topic, brief, plan, evidence digest, metadata, limitations, block và block lân cận, risk row và claim mapping. Chỉ giữ record hợp lệ, không cho positive record ghi đè negative trên context không đổi. Khi context thay đổi, review lại. `src/main.py` vẫn thực hiện đánh giá toàn thể và gate độc lập; final integrity và prompt trial/điều kiện export vẫn áp dụng. `src/payload.py` thu gọn aggregate lặp và advisory style passage (giữ locator, nội dung đầy đủ, claim/risk/access/negative records). Không đồng nghĩa với bỏ kiểm tra nội dung ở phần khác.

## 6. Telemetry và nghiệm thu

Xem `current_run_recovery`, `completion_dispatch`, `work_capacity_checks`, `recovery_budget`, `recovery_budget_events`, `risk_record_reuses`, `strict_release_audits[].recovery`, `unresolved_records`, checkpoint registry và `candidate_budget.same_run_recovery_attempts`. Phân biệt transport success, audit contract success và publication ready. Mọi dữ liệu của lần chạy trước chỉ phục vụ history/dedup, quota, source signals và chẩn đoán; không tiếp tục bản thảo cũ. Chỉ `ready_output_paths` và `generated_articles` mới biểu thị bài sẵn sàng để người dùng kiểm tra trước khi đăng. Xem QA đi kèm để biết phạm vi thử nghiệm.

## 7. Triển khai

Overlay ZIP lên repository v3.2.9. Giữ nguyên config sản xuất, workflow, requirements, secrets, state, output và report. Nếu có pin `AI_TREND_EXPECTED_VERSION`, đổi sang `3.3.0`. Commit, chạy Validate project, rồi `full` với `max_articles=1`, các bộ lọc category/product/topic để trống. Không cần chạy local. Kiểm tra report thực bằng `python -m src.qa_acceptance reports/<run-id>.json` trong CI hoặc môi trường kiểm thử. Không tuyên bố production pass chỉ dựa trên unit test hoặc mock provider. Nếu vẫn không ready, thu thập report, state, checkpoint evidence và registry tương ứng; không chia sẻ API key.
