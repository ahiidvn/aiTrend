# v2.3 — Gemini Provider Quota Upgrade (29/12/2026)

## Nguyên nhân

Report `52458375362-1` cho thấy mode reserve, trạng thái QUOTA_EXHAUSTED, `accounted_requests=24`, `configured_daily_remaining=0`, `provider_daily_blocked=false`, không gọi Gemini. Ba lượt trước dùng 10 + 9 + 5 request; đây là giới hạn tổng nội bộ của v2.2.1, không phải xác nhận Google đã hết quota. Quota riêng theo model của project trong ảnh AI Studio vẫn còn khả dụng theo thông tin hiển thị.

## Cơ chế v2.3

- Loại bỏ reserve/commit ngân sách trước khi chạy và các cap tổng ngày/lượt. Chỉ dùng provider rate profile theo model, giữ concurrency và job timeout 50 phút.
- `config/models.yaml` chứa RPM/TPM/RPD theo dashboard Free Tier người dùng cung cấp: Helium, Hydrogen, 3.8 Flash, 3.6 Flash, 3 Flash: 5 RPM / 250.000 input TPM / 20 RPD; 3.5 Flash-Lite và 3.1 Flash-Lite: 15 RPM / 250.000 input TPM / 500 RPD. `gemini-3-flash-preview` là ID được liệt kê trong tài liệu; từng trả 404 với key thực tế, được đặt cuối danh sách, không giả định chắc chắn hoạt động.
- Thứ tự mặc định mới ưu tiên hai Flash-Lite chưa dùng trong ảnh, sau đó 3.6 Flash, 3.8 Flash, Helium, Hydrogen, 3 Flash Preview. `GEMINI_MODELS` vẫn là override thứ tự. Model không thuộc Free Tier allowlist hoặc không có rate profile hợp lệ bị từ chối. Giá trị 0 trong một chiều quota nghĩa là bỏ qua model.
- Pacing RPM/TPM riêng từng model: lưu cửa sổ 60 giây trong state, kể cả khi chạy lại gần nhau. Dùng ước lượng byte bảo thủ trước request, cập nhật prompt_token_count thực tế nếu API trả metadata. Nếu chạm RPM/TPM, đợi đủ cửa sổ; không áp đặt nhịp chung 16 giây.
- RPD: số phản hồi nhận được từ API của từng model là mức sử dụng tối thiểu quan sát được. Chạm RPD đã khai báo thì chuyển model; HTTP 429 daily model-scoped có thể chặn sớm hơn theo quota thật. Failed attempts được đếm riêng; lỗi không được giả định là quota đã tiêu hết. Quota chung hoặc phạm vi daily không rõ: dừng an toàn. Quota 429 tạm thời xử lý Retry-After/RetryInfo và cooldown. 503/504, 404, JSON error có fallback và cooldown hữu hạn.
- Ngày quota Pacific reset theo quy tắc America/Los_Angeles. Không xóa state để reset quota. RPD của provider có thể khác số local do hoạt động ngoài ứng dụng, request lỗi, quota thay đổi hoặc runner bị hủy. `remaining_rpd_upper_bound` chỉ là cận trên ước tính từ phản hồi local, không phải quota còn lại chính xác trên AI Studio. Peak usage trong screenshot không được nhập vào state như số sử dụng hiện hành.
- `budget` trong execution JSON giữ tên để tương thích; `policy=provider_per_model`, `aggregate_request_cap=null`, `per_run_request_cap=null`, `models` chứa rate profile, local attempts/responses, token metadata, RPD upper bound và trạng thái model block. Lịch sử `requests`, `reservations` cũ không dùng để chặn live calls. Không tự xóa `pending`, `cache`, `history`, `model_health` hoặc quota provider đã ghi nhận.
- Giữ nguyên 5 giai đoạn biên tập, Quality Gate 90/100, 8 điểm sàn, 6 Reader Value checks, tiêu chuẩn nguồn, Markdown/HTML export. Giữ hạn chế kích thước input/output từng request, số bài và số vòng sửa (đây không phải quota ngày/lượt).

## Cách nâng cấp trên repository hiện tại

1. Sao lưu repository. Giải nén ZIP vào root (đúng `.github`, `src`, `tests`, `prompts`, `config`). ZIP không chứa state, output, rejected, reports hay config/settings.yaml, sources.yaml, categories.yaml, scoring.yaml. Các thiết lập biên tập hiện hành được giữ. File config/models.yaml được thay thế để thêm profile quota; nếu đã tự thêm model, hợp nhất allowlist/order/rate_limits theo dashboard của bạn.
2. Giữ Secret `GEMINI_API_KEY`. Giữ Variable `FREE_TIER_CONFIRMED=true` sau khi xác nhận Free Tier chưa bật billing.
3. Nếu đã đặt `GEMINI_MODELS`, xóa variable để dùng thứ tự mới trong YAML hoặc đặt thành `gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.6-flash,gemini-3.8-flash,gemini-helium,gemini-4-hydrogen,gemini-3-flash-preview`.
4. Có thể xóa các Variables cũ `MAX_REQUESTS_PER_DAY`, `MAX_REQUESTS_PER_RUN`, `MAX_REQUESTS_PER_MINUTE`, `MAX_INPUT_TOKENS_PER_MINUTE`, `REQUEST_INTERVAL_SECONDS` (workflow không còn đọc chúng). Tương tự, các key chữ thường trong settings.yaml cũ được loader tự bỏ qua, không cần sửa file để nâng cấp.
5. Commit lên default branch. Chạy mới Validate project (no Gemini quota). Không dùng Re-run jobs trên commit cũ. Sau khi Validate pass, chạy mới AI Trend & Blog Intelligence với mode full, max_articles=1. Không cần chờ mốc reset của giới hạn 24 cũ; nếu Google thật sự chặn quota thì tuân thủ thông báo của provider.
6. Đọc Job Summary/JSON: kiểm tra provider rate limits per model, model_attempts và stage_progress. Không có bước Reserve and persist request budget. Nếu đạt quality gate, bài ở `output/`; bài không đạt ở `rejected/` hoặc topic pending.

## QA

- 131/131 pytest passed (118 regression tests, 13 new/parameterized quota tests). Python 3.13.5. Mock Gemini, không có API key thật.
- Mô phỏng 24 request cũ, thực hiện thêm 26 mock request trên cùng một Flash-Lite trong cùng ngày Pacific; 50 accounted requests, không bị cap 18/24. RPM 15 được tôn trọng bằng fake clock, không gọi API.
- Mô phỏng năm lỗi của incident và tiếp tục sang Flash-Lite, pipeline tạo Markdown/HTML/quality report với mock editor responses. Không giảm tiêu chuẩn bài.
- Dùng bản sao state.json do người dùng cung cấp, tại thời điểm 2026-12-29 12:41:45 ICT: từ 24 lên 25 accounted requests, topic pending/reservations/history được giữ; SHA-256 file người dùng gửi không đổi. Không phân bổ 24 request cũ một cách giả định sang từng model.
- RPD 20/500, 429 model-scoped vs shared, RetryInfo, TPM/RPM windows, Pacific rollover, old settings/environment compatibility, zero limits và missing rate profile đều được test.
- Workflow YAML parse, kiểm tra không còn bước reserve và aggregate Variables, Python compileall, offline configuration validation. Không gọi Google hoặc GitHub trực tiếp. Chưa xác nhận khả năng sinh bài thật trên model/key của người dùng; không bảo đảm provider không quá tải hoặc mọi bài qua quality gate.

## Tài liệu chính thức

- https://ai.google.dev/gemini-api/docs/rate-limits
- https://ai.google.dev/gemini-api/docs/models
- https://ai.google.dev/gemini-api/docs/troubleshooting
- Dashboard project: https://aistudio.google.com/rate-limit

Google có thể thay đổi giới hạn theo project/tier/model, và số quota hiển thị có thể là peak trong khoảng thời gian được chọn. Phải cập nhật rate profile khi dashboard đổi. Không tự đổi API key/project để vượt giới hạn chung hoặc dùng billing.
