# AI Trend & Blog Intelligence v3.1.0 — Fresh Discovery

Nghiên cứu công nghệ AI và biên tập bài tiếng Việt cho **ahi.id.vn** bằng Gemini Developer API Free Tier trên GitHub Actions. Không cần server, giao diện hay cài đặt local; không tự động đăng Blogger. Bài `ready` vẫn cần aHí kiểm tra trước khi đăng.

## Nâng cấp từ v3.0.5

Giải nén ZIP vào thư mục gốc repository v3.0.5, ghi đè các file được cung cấp. Gói không chứa cấu hình sản xuất, state, output, rejected hoặc báo cáo cũ. Không xóa dữ liệu quota hay lịch sử bài đã tạo.

**Mỗi lần chạy `full` hoặc `discovery-only` là một lượt quét mới.** Mặc định `editorial_run_policy: fresh_only` (tự động bật `fresh_discovery`). Không nạp topic/URL từ `pending`, không đọc bản nháp, kết quả audit hay phản hồi Gemini từ lần chạy trước. Chỉ dữ liệu nguồn thu được trong lượt quét hiện tại được chọn làm ứng viên và bằng chứng. Một chủ đề từng thất bại có thể xuất hiện lại nếu thực sự được phát hiện và xếp hạng lại trong lần quét mới; khi đó nghiên cứu/viết lại từ đầu, không khôi phục bản nháp cũ. Mọi bài đã tạo/đã đăng vẫn phải qua chống trùng.

- Xếp hạng tín hiệu hiện tại: `current_attention`, `recent_activity`, `established`, `unconfirmed`, sau đó điểm chủ đề. Không tuyên bố có lượng tìm kiếm thực tế nếu chỉ có tín hiệu proxy. Các chủ đề evergreen có căn cứ được giữ ở hạng thấp hơn như phương án dự phòng, không giả định chúng đang hot.
- Đồng bộ RSS/Atom ahi.id.vn trước chọn chủ đề; giữ cache chỉ mục bài đã đăng và sitemap để chống trùng. Nếu feed lỗi, dùng chỉ mục cũ khi có và báo giới hạn độ phủ. Không dùng cache này làm nguồn phát hiện chủ đề mới.
- Tự thử lại lỗi Gemini, đổi model theo chính sách Free Tier và sửa đúng phần chưa đạt trong cùng lượt chạy. Không tiếp tục công việc dang dở sang lượt chạy sau. Checkpoint/rejected cũ và mới là hồ sơ để kiểm tra, không phải nguồn nội dung cho lần chạy kế tiếp.
- Giữ ngưỡng 90/100, các điểm sàn, chiều sâu, kiểm chứng dữ kiện, lập luận, thử nghiệm prompt, chống trùng và quy tắc xuất HTML. Mặc định deep/adaptive thử tối đa ba ứng viên khi `max_articles=1`; có thể chỉnh `completion_candidate_attempts` theo nhu cầu. Không ép xuất bài nếu không đạt chất lượng.

### Cách chạy

Commit gói nâng cấp, chạy **Validate project (no Gemini quota)**. Chạy `discovery-only` để kiểm tra xếp hạng mà không gọi Gemini. Sau đó chạy `full`, `max_articles=1`, để trống `category`, `product`, `topic` để không giới hạn lượt quét vào chủ đề cũ. Nếu từng đặt `completion_candidate_attempts: 1`, có thể đưa về `3` để thử thêm ứng viên mới khi bài đầu thất bại.

Mặc định đã được áp dụng trong mã, không bắt buộc sửa YAML sản xuất. Nếu muốn ghi rõ chính sách, thêm vào `config/settings.yaml`:

```yaml
editorial_run_policy: fresh_only
fresh_discovery: true
completion_candidate_attempts: 3
```

`legacy_resume` chỉ còn là chế độ tương thích có chủ đích với các kiểm thử lịch sử; không bật cho yêu cầu fresh-only. Chính sách này khác việc khôi phục lỗi kỹ thuật trong một lần chạy.

Giữ `GEMINI_API_KEY` trong Actions Secrets; xác minh project không billing và model/rate profile theo AI Studio trước khi đặt `FREE_TIER_CONFIRMED=true`. Không fallback trả phí. Lịch chạy hiện tại và cấu hình model/quota không đổi. Chế độ `validate`, `preflight`, `dry-run`, `smoke-test` vẫn hoạt động như trước; chúng không phải lượt phát hiện chủ đề.

## Kiểm tra kết quả

Báo cáo JSON có `application_version: 3.1.0`, `editorial_run_policy: fresh_only`, `previous_work_ignored`, `topic_decisions[].current_signal_band`, `topic_decisions[].discovery_rank` (ứng viên được chọn), `resumed_checkpoints: []`, `pending_topics: 0`. Cache hit cùng lượt chạy vẫn có thể lớn hơn 0. Chỉ `ready_output_paths` và `generated_articles` xác nhận bài tự động đã xuất thành công. Không coi checkpoint/rejected là bài ready.

Chi tiết: [FRESH-DISCOVERY-v3.1.0.md](docs/FRESH-DISCOVERY-v3.1.0.md), [QA-v3.1.0.md](docs/QA-v3.1.0.md). Các tài liệu phiên bản trước mô tả chính sách lịch sử; khi có khác biệt, README và tài liệu v3.1.0 được ưu tiên.
