# QA v3.3.0 — Incident regression & acceptance

## Kết quả thực thi

- 465 test kế thừa: PASS, 80,15 giây (`v330-full-legacy-tests.log`). Một integration test v3.2.9 được cập nhật kỳ vọng thứ tự thực thi: hoàn thiện ứng viên thứ nhất trước khi viết ứng viên thứ hai; không thay kỳ vọng gate hoặc chất lượng.
- 20 test hồi quy mới: PASS, 2,90 giây (`v330-incident-tests.log`).
- 1 test kết hợp pipeline thực với provider/nguồn mô phỏng: PASS, 2,93 giây (`v330-combined-test.log`).
- Tổng 486 test riêng biệt đã pass qua ba đợt, không phải kết quả một lệnh pytest chạy 486 test. Test kết hợp được thêm sau đợt 20 test. Không có cuộc gọi Gemini live, sản phẩm được thử bằng fixture, không chứng nhận tính đúng đắn ngữ nghĩa của bài thật.

## Traceability theo yêu cầu QA

| ID | Triển khai | Kiểm chứng / giới hạn |
|---|---|---|
| DEV-01 | Dynamic completion-first scheduler | Pipeline mock chỉ tạo 1 manuscript trước ready |
| DEV-02 | Provider-aware admission, queue không phụ thuộc vòng fresh | Queue đóng fresh vẫn có thể phục hồi; không có model thì ghi lý do; combined 503 fallback |
| DEV-03 | Gate-specific paired source anchors | Lỗi anchor từ incident, chọn lại cặp hợp lệ; fail closed khi không có bằng chứng |
| DEV-04 | Request scope, sanitized retry, registry/diagnostics | Wrong source/gate không phân giải; không lặp stale anchor |
| DEV-05 | Subject/entity registries riêng | Headline nguồn không được chọn làm subject nonproduct nếu vắng trong bài; retry vẫn kiểm toàn SEO schema |
| DEV-06 | Missing material span + offsets + unit ID | Reviewer nhận đúng câu cần map; vẫn sử dụng unit-level review |
| DEV-07 | ErrorKind, exact duplicate outcomes | Caveman được xếp queue, bài trùng thật bị loại |
| DEV-08 | Lossless URL literal normalization | Loopback hợp lệ, idempotent; private IP, unknown URL, link/HTML không được hợp thức hóa |
| DEV-09 | Negative finding guard | Không chấp nhận bản vá giữ nguyên contradicted passage; giữ negative trong reuse; không giả định bài Caveman thật đã sửa |
| DEV-10 | Context/digest-bound risk reuse | Đổi block/evidence/run thì không reuse; negative không bị positive ghi đè trên context giữ nguyên |
| DEV-11 | Deadline, eligible model, cooldown admission | Local quota upper bound, không phải quota live hoặc dự báo chính xác số request cần |
| DEV-12 | Reserve 120s trong 480s, wait reason accounting | Fresh không tiêu reserve, giới hạn toàn run/ứng viên giữ nguyên |
| DEV-13 | Compact diagnostic projection | Các kiểm thử payload/gate kế thừa pass; chưa đo mức giảm token Gemini live |
| DEV-14 | Missing span, anchor registry, scheduler/capacity telemetry | Fixture tests kiểm tra dữ liệu chẩn đoán và reason queue blocked |
| DEV-15 | Incident replay + real pipeline mock | Đọc fixture từ report 52897528180-1; test kết hợp invalid gate + 503 + fallback + đủ gate + integrity + article.md/html; **production live chưa nghiệm thu** |

## Điều kiện bảo toàn

Không giảm ngưỡng quality score và dimension floors, depth/source/overlap, duplicate protection, independent mandatory gates, final integrity hoặc prompt trials. Không bỏ qua lỗi audit để xuất file ready. Không thêm fallback trả phí, không thay model/quota hoặc state sản xuất. Bản thảo cũ không được tái sử dụng qua các run. Checkpoint và rejected không phải ready.

## Production acceptance — chưa xác minh

1. Validate project ở commit mới; report xác nhận application/editorial version 3.3.0, strict-release-3.3.0, correct git SHA và fresh_only.
2. Run full mới, một bài, không dùng lại checkpoint từ run trước. Kiểm tra completion dispatch ngay khi queue có ứng viên đủ điều kiện; mọi chờ tuân thủ budget và Free Tier.
3. `generated_articles >= 1`, ready path có cả `article.md` và `article.html`; xác nhận score/floors, coverage toàn bộ units/gates, digest nhất quán, final integrity và prompt trial áp dụng. Chạy `python -m src.qa_acceptance reports/<run-id>.json`. Duyệt người thật trước đăng Blogger.
4. Nếu không có bài ready, giữ fail-closed, kiểm tra nguyên nhân và tiếp tục nâng cấp dựa trên report thật. Không coi mọi run không ready là lỗi kỹ thuật; nguồn thiếu, dữ kiện không chứng minh được, quota/provider đều có thể là lý do chính đáng. Không hạ chuẩn để đạt KPI số lượng.
