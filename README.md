# AI Trend & Blog Intelligence v3.0 — Adaptive Editorial & Trend Recovery

Nghiên cứu công nghệ AI và biên tập bài tiếng Việt cho **ahi.id.vn** bằng Gemini Developer API Free Tier trên GitHub Actions. Không cần server, giao diện hay cài đặt local; không tự động xuất bản Blogger. Bài `ready` vẫn cần aHí kiểm tra trước khi đăng.

## Nâng cấp từ v2.9

Giải nén ZIP vào thư mục gốc repository v2.9, ghi đè các file có trong ZIP (bao gồm `.github`). Gói không chứa `config/`, `state/`, `output/`, `rejected/` hoặc `reports/`. Giữ nguyên cấu hình model/quota, lịch sử bài, cache và checkpoint. Các tài liệu v2.x mô tả chính sách lịch sử; v3.0 thay quy định sáu thành phần, số từ prompt và số bước AI cố định bằng kiểm tra theo mục đích, đầu ra và thử nghiệm thực tế trong phạm vi hỗ trợ.

1. Commit tất cả file nâng cấp. Repository phải cho phép `GITHUB_TOKEN` ghi các file kết quả vào nhánh mặc định; tuân thủ branch protection.
2. Giữ `GEMINI_API_KEY` trong Actions Secrets. Chỉ đặt Actions Variable `FREE_TIER_CONFIRMED=true` sau khi đã xác minh API project không có billing và các model trong `config/models.yaml` được dùng Free Tier. Cấu hình rate limits theo AI Studio của chính project, không dùng giới hạn suy đoán. Không có fallback trả phí hay cap tổng request/ngày do app đặt.
3. Chạy Actions → **Validate project (no Gemini quota)** với commit mới.
4. Có thể chạy `discovery-only` để kiểm tra nguồn và chủ đề mới (không gọi Gemini). Chạy `full` với `max_articles=1`, các bộ lọc để trống để app tìm chủ đề nổi bật, đồng thời ưu tiên hoàn thành bài có checkpoint. `max_articles` là mục tiêu số bài/ứng viên biên tập, không phải cap request.
5. Theo dõi Actions Job Summary, `reports/<run>-<attempt>.json` và checkpoint. `output/YYYY-MM-DD/.../article.md`, `article.html` mới là sản phẩm đạt gate; báo cáo `prompt-test-report.json` đi kèm. Bài trong `rejected/` hoặc checkpoint chưa đạt, không đăng nguyên trạng.

## Chế độ và mặc định v3.0

- `validate`: kiểm tra cấu hình/state offline; `preflight`: kiểm tra cấu hình chạy thật/credentials, không gọi API. `dry-run`: kiểm tra khung báo cáo offline. `smoke-test`: gọi Gemini thử kết nối. `discovery-only`: lấy nguồn công khai và chọn chủ đề, không gọi Gemini. `full`: nghiên cứu, phục hồi, hoàn thiện, kiểm duyệt và xuất bài.
- `prompt_format_policy: adaptive`, `prompt_runtime_tests: true`, `fresh_discovery: true`, `transient_recovery_rounds: 2`, `transient_wait_seconds: 150` là mặc định mới trong `src/config.py`. Không cần thêm vào YAML nếu dùng mặc định. `legacy_fixed` chỉ để tương thích kiểm thử lịch sử; không nên bật cho nội dung mới.
- Lịch workflow mặc định mới: 08:15, 13:15, 18:15 ICT (01:15, 06:15, 11:15 UTC). Sửa cron theo nhu cầu. Job 50 phút, bước sinh bài có cửa sổ mềm 40 phút để lưu kết quả. GitHub có thể trì hoãn lịch; runner bị hủy cứng trước khi commit có thể mất tiến độ mới nhất.
- Vẫn giữ Quality Gate 90/100, các điểm sàn, chiều sâu văn xuôi, chống trùng, nguồn/trích dẫn và đối chứng cuối. Không bắt buộc mọi bài có prompt. Prompt văn bản có thử nghiệm bằng Gemini với dữ liệu tổng hợp; chỉ công bố rõ phạm vi. Prompt ảnh/video/agent cần công cụ bên ngoài có hướng dẫn kiểm tra thủ công, không giả định đã thực thi. Kết quả test được lưu, không chạy mã sinh ra hoặc tác vụ bên ngoài.

Chi tiết thiết kế, cấu hình, nguồn tham khảo, tiêu chí nghiệm thu và giới hạn: [ADAPTIVE-TREND-RECOVERY-v3.0.md](docs/ADAPTIVE-TREND-RECOVERY-v3.0.md).
