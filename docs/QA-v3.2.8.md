# QA v3.2.8 — Completion-first Editorial Engine

## Dữ liệu và môi trường

Base: `AI-Trend-Blog-Intelligence-v3.2.7-resilient-execution-complete-code-upgrade.zip`, SHA-256 `d5a343999e7efac9f8d7e53455738eefd26c9967822c7a9dbd3375cd911420f4`.
Incident: `52813422172-1.json`, `state(20261231-004054).json`. Regression fixture là các trường chẩn đoán trích từ report, không chứa toàn bộ raw response/evidence gốc hoặc bài viết. Provider responses của test là giả lập. Không có key Gemini hoặc Google GenAI SDK trong môi trường kiểm tra; chưa chạy live Actions.

## Ma trận xử lý backlog

| DEV | Phạm vi | Kết quả triển khai và kiểm chứng |
|---|---|---|
| 01 | HTTP 400 | Phân loại an toàn; chặn exact retry; compact schema có giới hạn. Test category, signature, không gửi trùng, request thay đổi. |
| 02 | Global recovery | Cap tích lũy run và candidate; test hai candidate dùng chung cap. |
| 03 | Candidate time | Admission, deadline riêng, kiểm tra trước API/wait; test candidate budget. |
| 04 | Completion-first | Bảo vệ bản thảo hiện tại gần đạt, gia hạn một lần; test grace. Chưa có queue đa bản thảo để quay lại. |
| 05 | Depth | Sửa theo tiến bộ và feedback; test predicate 66→29→0 và negative control lỗi mới. Regression cũ kiểm tra local completion và output giả lập. Chưa replay toàn bộ manuscript Microsoft vì không có bản thảo. |
| 06 | Semantic repair | Schema một block, code bind ID; test reject trường ngoài phạm vi; pipeline regression xác nhận đúng block và xuất bộ file. |
| 07 | SEO | Concept/method/person...; test method hợp lệ, subject/entity bịa đặt bị chặn. |
| 08 | Editorial distinction | Statement class/anchor/prompt; không thêm miễn trừ factual claim. Regression strict audit/claim evidence tiếp tục chạy. |
| 09 | Grounded workflow | Blueprint/drafting instruction + local technical validators; chưa có full validator riêng tại blueprint. |
| 10 | Workflow repair | Test bản sửa command phát sinh URL sai bị từ chối, lần sau nhận feedback và sửa đúng step, các section không đổi. |
| 11 | Research registry | Test anchor nguồn đúng được resolve, ID sai nguồn không resolve. |
| 12 | Finding repair | Test thay finding hỏng, giữ nguyên hai finding đã hợp lệ, pass validate_brief. |
| 13 | Feature inventory | Test headline Niels Provos bị nhận diện không phải tên feature, tên feature thật vẫn hợp lệ. |
| 14 | Review repair | Giữ cơ chế sửa record riêng và negative verdict của v3.2.7; regression cũ. |
| 15 | Diagnostics | Category/hash, candidate admission/deferral, workflow field, append rejection details, semantic block IDs, finding repairs. |
| 16 | Digest | Reuse cùng run chỉ khi exact PASS audit còn hợp lệ, không tái dùng audit stale hoặc từ lần chạy trước. Regression cũ xác nhận thay article/source làm audit cũ không hợp lệ. |
| 17 | Incident regression | Fixture report thật + test tái hiện tình huống bằng provider giả lập; không phải replay nguyên xi mọi response của run. |
| 18 | Live end-to-end | **CHƯA NGHIỆM THU.** Cần Actions full với Gemini Free Tier và dữ liệu mới. |

## Kết quả test

- Full suite: **440 passed in 59.33s**, exit code 0 (424 test từ baseline + 16 trường hợp mới).
- Targeted v3.2.8 regression: 16 passed in 1.24s.
- Compileall `src tests`: PASS.
- Package verification: tất cả file trong overlay gốc được giữ lại; chỉ README, src, prompts, tests, docs; không ghi đè production state/config/workflows.
- Test log: `docs/v328-complete-tests.log`.

## Quyết định QA

- Offline regression: PASS nếu toàn bộ suite và compile/package checks thành công.
- Production acceptance: PENDING. Không có căn cứ khẳng định lỗi HTTP 400 gốc là schema cụ thể nào, throughput mới sẽ đạt mức nào, hoặc mỗi run sẽ có bài ready. API availability và chất lượng thực tế phụ thuộc nguồn và phản hồi live.
- Không thay đổi gate điểm 90, điểm sàn, chính sách nguồn, chống trùng, strict/integrity checks hoặc trạng thái human approval. Không tuyên bố bài thật được tạo trong môi trường kiểm thử.
