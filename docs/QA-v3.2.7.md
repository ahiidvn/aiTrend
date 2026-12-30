# QA v3.2.7 — DEV verification and release handover

## Kết quả kiểm thử

**424 passed in 154.85s (0:02:34)** — toàn bộ suite offline `python -m pytest -q` trên mã nguồn cuối cùng. Bao gồm 404 test cũ và 20 test mới. Python compileall/AST validation đều đạt. Offline configuration validation (`--mode validate`) với test fixture độc lập đạt. Không gọi Gemini thật, không chạy workflow production, không thay đổi state/config của người dùng.

Các lần kiểm thử trung gian: full suite đầu tiên phát hiện 6 lỗi tương thích với Reviewer test double thiếu report; đã sửa phần telemetry để không đòi thuộc tính ngoài hợp đồng. Sau đó test mới phát hiện không nhận dạng engineer hours; đã bổ sung `labor_seconds` riêng với thời gian xử lý. Kết quả 424/424 trên phiên bản cuối đã bao gồm các sửa lỗi này.

## Regression mới

| Hạng mục | Kết quả offline |
|---|---|
| Đọc lại đúng record từ run 52775535489-1 (35 calls, 17 successes, 11/13 units) | PASS |
| 15 phút và 370 giờ công không nằm trong đoạn nguồn rollout | PASS: typed mapping bị chặn |
| Phần trăm khác bội số, phút/giây, giờ công khác giờ xử lý | PASS |
| Giá input/output đảo vai trò và giá trên nghìn/triệu token | PASS |
| Edit khác split; split khác export SVG; read không suy ra write | PASS |
| Export revalidation không chấp nhận source anchor đúng chữ nhưng thiếu đại lượng | PASS |
| Claim-level recovery: chọn nguồn chính xác có số liệu với đối chứng synthetic | PASS |
| Claim-level recovery: verdict uncertain giữ nguyên và chặn | PASS |
| Gate source coverage nhận resolved claim pairs sau repair | PASS |
| Model cooldown mở lại sau retry thường; preview HTTP 404 không được gọi | PASS, mô phỏng clock/provider |
| Deadline hết: không phát sinh request mới | PASS |
| Deferral ghi stage/coverage/lỗi, không dùng score stale | PASS |
| Stage cost thống kê request, success, contract failure theo report gốc | PASS |
| Final Review truncated hai lần: tách risk / scores / publication; giữ lỗi nội dung | PASS |
| Collector fallback kênh đã cấu hình: nguồn bị robots lỗi vẫn ghi failure | PASS, fetch giả lập |
| Prewrite novelty verdict overlapping: chặn trước drafting | PASS |
| QA acceptance: report cũ không có bài ready, output thiếu đều bị chặn | PASS |
| QA acceptance: synthetic artifact đồng nhất được nhận; sửa coverage thành thiếu thì bị chặn | PASS |

Các test parametrized được tính riêng trong tổng 20 test mới. Các test cũ giữ nguyên, không xóa hay vô hiệu hóa cổng chất lượng.

## Trạng thái nghiệm thu

- Code regression: PASS (424/424).
- Kiểm soát publication: PASS trong phạm vi hợp đồng/test fixtures; giữ fail-closed.
- Replay incident: PARTIAL INPUT REPLAY. Fixture gồm excerpt, model health, timestamps, outcomes, coverage, error records lấy từ report/state đã cung cấp. Không có full manuscript/evidence/raw responses nên không thể tái hiện đầy đủ ngữ nghĩa.
- Live provider resilience, output conversion rate, token/time improvement, actual Blogger article quality: NOT VERIFIED LIVE. Cần chạy full trên repository GitHub Actions với secret và cấu hình Free Tier của người dùng, sau đó đọc bài và đối chiếu nguồn. Không được diễn giải offline pass là bảo đảm tạo bài thành công ở mọi lần chạy.
- Live integration acceptance: chạy `full` và dùng `python -m src.qa_acceptance reports/<run-id>.json` trên report và output mới. Validator kiểm tra version, fresh_only, ready output count, audit coverage, score/floors, digest và trạng thái human approval pending. Đây là kiểm tra tính nhất quán của artifact, không xác nhận nguồn bên ngoài hay chứng minh lần chạy là thật. Đã thử trên report v3.2.6 thực tế: exit 1, vì sai phiên bản và không có ready output.

## Package

Overlay đầy đủ `src/`, `prompts/`, `tests/`, `docs/`, `README.md`. Không chứa production config, workflow, credentials, state, output, rejected, reports hay cache. `tests/fixtures/config/` chỉ là bộ cấu hình độc lập cho test; không ghi đè `config/` của repo. Không thay đổi model/quota allowlist. Mọi ready article vẫn chờ duyệt của người dùng.

Xem `RESILIENT-EXECUTION-v3.2.7.md` cho mapping 20 yêu cầu DEV, quyết định kỹ thuật và giới hạn. Log đầy đủ: `v327-final-full-tests.log`.
