# Fresh Discovery v3.1.0

## Yêu cầu và phạm vi

Mỗi execution quét nguồn công khai lại và lựa chọn chủ đề theo tín hiệu hiện tại. Không sử dụng backlog/bản nháp cũ để cố hoàn tất bài. Cơ chế recovery mặc định của v3.0.5 bị thay thế; tiêu chuẩn biên tập và quota không thay đổi.

## Ranh giới dữ liệu giữa các lượt chạy

| Dữ liệu | Fresh-only |
|---|---|
| `pending` | Xóa con trỏ hàng đợi đang hoạt động khi bắt đầu `full`/`discovery-only`; không ghi chủ đề chờ mới |
| `state.sources` | Không đọc hàng nguồn cũ để thay lượt thu thập mới, kể cả lỗi fetch; chỉ lưu quan sát mới |
| `state.cache` | Không đọc/phát lại; dữ liệu lịch sử có thể vẫn nằm trong state theo quy tắc prune hiện hành |
| `reports/checkpoints` | Chỉ ghi checkpoint của lượt hiện tại, không phục hồi bản nháp/brief/audit/step từ lịch sử |
| `completion_stalls` và `editorial_rejections` | Không dùng để ưu tiên hoặc tái chọn chủ đề |
| `state.history` | Giữ để chống trùng bài đã tạo |
| `state/published-posts.json` | Giữ/sync chỉ mục bài đăng Blogger để chống trùng; dùng dự phòng khi feed lỗi, báo độ phủ |
| `trend_observations` | Giữ quan sát công khai quá khứ để so sánh với quan sát mới; không đưa chủ đề cũ vào danh sách |
| `quota`, `model_health` và cửa sổ RPM/TPM | Giữ nguyên cơ chế giới hạn Free Tier, không reset quota |
| Cache Gemini trong bộ nhớ | Chỉ trong một client/lượt chạy; cache giới hạn như cấu hình, loại phản hồi sai khi cần |

`legacy_resume` là đường dẫn tương thích có chủ đích cho bộ kiểm thử cũ. Mặc định `fresh_only` nếu không khai báo, ép bật fresh_discovery ngay cả YAML cũ đặt false. Không sử dụng legacy_resume trong repository sản xuất theo yêu cầu này. Không cần xóa toàn bộ state hoặc checkpoint để kích hoạt.

## Quét và xếp hạng

1. Đồng bộ bài đã đăng; quét toàn bộ nguồn đang bật phù hợp bộ lọc hiện tại. Bỏ qua nguồn lỗi và báo lỗi thay vì phát lại danh sách lưu cũ. Lượt quét vẫn chịu các giới hạn `max_source_items`, `max_fetch_pages`, thời gian chờ, robots và mạng đã có. Không phải quét toàn bộ Internet.
2. Lấy văn bản nguồn hiện tại và cập nhật tín hiệu Google Trends RSS (VN/US), HN, GitHub, tài liệu/changelog và các nguồn đã cấu hình. Chỉ anchor/nguồn phụ có `fresh_observation=true` đủ điều kiện vào dossier. Tính độ mới theo ngày công bố/cập nhật và thời điểm push với repository. Không coi `updated_at` vì thay đổi sao là ngày phát hành.
3. Kiểm tra lịch sử bài hoàn thiện, chỉ mục RSS đã đăng, chất lượng và phạm vi nguồn.
4. Phân nhóm tín hiệu hiện tại theo thứ tự ưu tiên:
   - `current_attention`: khớp cụm truy vấn vùng đang tăng; hoặc thảo luận HN trong cửa sổ lookback có ít nhất 10 điểm hay 3 bình luận; hoặc repo được quan sát tăng ít nhất 5 sao trong 0,5–168 giờ. Đây là heuristic quan tâm, không chứng nhận chủ đề viral.
   - `recent_activity`: nguồn được công bố/cập nhật trong lookback, hoặc repo mới tạo/push; không mặc định có release mới.
   - `established`: repo có ít nhất 100 sao tích lũy, được quan sát lại nhưng thiếu tín hiệu mới mạnh.
   - `unconfirmed`: tài liệu vừa thu thập được nhưng chưa có tín hiệu mới kiểm chứng. Xếp cuối; có thể dùng nếu phù hợp và đủ nguồn, không quảng bá là hot trend.
   Trong nhóm, xếp điểm chủ đề giảm dần và ưu tiên đối chứng nhiều nguồn khi hòa điểm. Các ngưỡng chỉ để xếp hạng, không bỏ kiểm chứng dữ kiện hoặc hạ Quality Gate. Không dùng điểm/thiếu hụt bản nháp cũ để sắp lịch.
5. Tạo research brief, kế hoạch lập luận, bản nháp mới; xử lý có giới hạn các phần thiếu và kiểm duyệt đầy đủ. Retry cùng lượt chạy được giữ. Nếu ứng viên bị từ chối, thử ứng viên tiếp theo trong ngân sách ứng viên/thời gian hiện hành. Nếu quota/chính sách provider buộc dừng thì lưu báo cáo, không queue lại bài cho lịch sau.
6. Chống trùng lần cuối, chỉ export `output/` nếu tất cả gate bắt buộc đạt. Bản nháp chưa đạt vào rejected/checkpoint. Lượt tiếp theo bắt đầu từ bước 1.

Cùng một chủ đề cũ có thể tự xuất hiện lại trong feed/current scan. Nó phải cạnh tranh công bằng với chủ đề khác, không được phục hồi bản nháp cũ. Không blacklist vĩnh viễn mọi bài từng thất bại vì chúng có thể trở lại đúng xu hướng; bài đã hoàn thiện/đã đăng vẫn bị kiểm tra trùng.

## Chẩn đoán

- `previous_work_ignored` đếm hàng đợi, cache cũ và stall record tại đầu lượt chạy.
- `topic_decisions` ghi `resumed=false`, `current_signal_band`, `current_signal_reason`, `discovery_origin=current_scan` cho ứng viên đủ nguồn, `discovery_rank` khi được chọn. Xem thứ tự discovery_rank, không thứ tự vật lý của mảng quyết định.
- `completion_candidates` (full) theo xếp hạng mới, `resumable=false`; `resumed_checkpoints=[]`; `pending_topics=0`.
- `cache_hits` chỉ có thể là cache trong cùng execution, không nhất thiết luôn bằng 0.
- Nếu không có ready_output, kiểm tra status/quality gate/report; không gán nhãn đạt vì chỉ đổi chính sách phát hiện.
