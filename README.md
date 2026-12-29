# AI Trend & Blog Intelligence v3.0.4 — Mixed Integrity Completion Recovery

Nghiên cứu công nghệ AI và biên tập bài tiếng Việt cho **ahi.id.vn** bằng Gemini Developer API Free Tier trên GitHub Actions. Không cần server, giao diện hay cài đặt local; không tự động xuất bản Blogger. Bài `ready` vẫn cần aHí kiểm tra trước khi đăng.

## Nâng cấp từ v3.0.3

Giải nén ZIP vào thư mục gốc repository v3.0.3, ghi đè các file được cung cấp. Gói không chứa `config/`, `state/`, `output/`, `rejected/` hoặc `reports/`. Giữ nguyên model/quota, cache, checkpoint và bài đã tạo.

- v3.0.4: khôi phục kết hợp bản ghi luận điểm, chiều sâu và câu trả lời; chọn mã đoạn trích ngay từ lượt kiểm duyệt đầu khi đủ ngân sách input. Lưu audit theo ngữ cảnh, không hạ chuẩn chất lượng. Chi tiết: [INTEGRITY-COMPLETION-v3.0.4.md](docs/INTEGRITY-COMPLETION-v3.0.4.md).
- v3.0.3: kiểm tra bằng mã đoạn trích nguyên văn cho bản ghi integrity, sửa riêng trích dẫn lỗi, bổ sung văn xuôi còn thiếu mà không viết lại đoạn đã đạt. Hỗ trợ robots.txt chuyển hướng và gzip có giới hạn. Chi tiết: [PRECISION-COMPLETION-v3.0.3.md](docs/PRECISION-COMPLETION-v3.0.3.md).
- RSS/Atom ahi.id.vn được đồng bộ trước chọn chủ đề. Cache riêng `state/published-posts.json`; đối chiếu tiêu đề, slug, link nguồn và độ trùng văn xuôi. Không tốn Gemini request cho kiểm tra này. Nếu feed lỗi, dùng cache/sitemap và cảnh báo độ phủ.
- `max_articles=1` là mục tiêu một bài ready; với deep/adaptive mặc định thử đến ba ứng viên nếu ứng viên đầu chưa đạt. Sửa riêng workflow khi lỗi integrity thực sự chỉ thuộc bước đó. Không giảm gate hay thử lại verdict tiêu cực để lấy pass.
- Commit các file nâng cấp, chạy **Validate project (no Gemini quota)** ở commit mới. Chạy `discovery-only` để kiểm tra `published_feed`; sau đó `full`, `max_articles=1`, không đặt bộ lọc nếu muốn tìm chủ đề mới tự động.
- Giữ `GEMINI_API_KEY` trong Actions Secrets; xác minh project không billing và model/rate profile theo AI Studio trước khi đặt `FREE_TIER_CONFIRMED=true`. Không fallback trả phí.
- Kiểm tra `ready_output_paths`; chỉ `output/.../article.md` và `article.html` sau gate mới là bản ready. Không coi checkpoint/rejected là bài hoàn chỉnh.

Cấu hình, cơ chế đối chiếu, giới hạn và QA: [PUBLISHED-DEDUPE-v3.0.2.md](docs/PUBLISHED-DEDUPE-v3.0.2.md).

## Chế độ và chính sách biên tập kế thừa từ v3.0

- `validate`: kiểm tra cấu hình/state offline; `preflight`: kiểm tra cấu hình chạy thật/credentials, không gọi API. `dry-run`: kiểm tra khung báo cáo offline. `smoke-test`: gọi Gemini thử kết nối. `discovery-only`: lấy nguồn công khai và chọn chủ đề, không gọi Gemini. `full`: nghiên cứu, phục hồi, hoàn thiện, kiểm duyệt và xuất bài.
- `prompt_format_policy: adaptive`, `prompt_runtime_tests: true`, `fresh_discovery: true`, `transient_recovery_rounds: 2`, `transient_wait_seconds: 150` là mặc định mới trong `src/config.py`. Không cần thêm vào YAML nếu dùng mặc định. `legacy_fixed` chỉ để tương thích kiểm thử lịch sử; không nên bật cho nội dung mới.
- Lịch workflow mặc định mới: 08:15, 13:15, 18:15 ICT (01:15, 06:15, 11:15 UTC). Sửa cron theo nhu cầu. Job 50 phút, bước sinh bài có cửa sổ mềm 40 phút để lưu kết quả. GitHub có thể trì hoãn lịch; runner bị hủy cứng trước khi commit có thể mất tiến độ mới nhất.
- Vẫn giữ Quality Gate 90/100, các điểm sàn, chiều sâu văn xuôi, chống trùng, nguồn/trích dẫn và đối chứng cuối. Không bắt buộc mọi bài có prompt. Prompt văn bản có thử nghiệm bằng Gemini với dữ liệu tổng hợp; chỉ công bố rõ phạm vi. Prompt ảnh/video/agent cần công cụ bên ngoài có hướng dẫn kiểm tra thủ công, không giả định đã thực thi. Kết quả test được lưu, không chạy mã sinh ra hoặc tác vụ bên ngoài.

Chi tiết thiết kế, cấu hình, nguồn tham khảo, tiêu chí nghiệm thu và giới hạn: [ADAPTIVE-TREND-RECOVERY-v3.0.md](docs/ADAPTIVE-TREND-RECOVERY-v3.0.md).
