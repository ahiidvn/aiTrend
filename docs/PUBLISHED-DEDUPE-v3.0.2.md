# v3.0.2 — Published Blog Deduplication & Candidate Recovery

## Lỗi được ghi nhận từ run 52502108099-1

- 29/40 nguồn thành công; 17 ứng viên đạt điều kiện; chỉ một ứng viên được biên tập.
- Cursor Voice Chat: 96/100, 1.846 token từ theo bộ đếm ứng dụng, 1.530 token văn xuôi, 5 mục phát triển; structural deficit = 0. Hai lỗi cuối: `Depth review found incomplete reasoning or utility: workflow_1`, `Reader answer has no traceable evidence: 0`.
- 9 Gemini requests (8 responses, 1 HTTP 503), 96.564 token; không có tín hiệu hết quota theo report. Bài nằm trong rejected, không có ready_output_paths. State có một bản ghi lịch sử MoneyPrinterTurbo từ v2.6; lịch sử tạo bài không đồng nghĩa bài đã đăng trên Blogger.
- v3.0.1 chỉ sửa hồ sơ kiểm duyệt khi tất cả lỗi là thiếu hồ sơ. Nếu có đánh giá nội dung tiêu cực, không được re-vote để lấy kết quả pass. v3.0.2 xác định lỗi thực sự chỉ thuộc workflow nào, sửa đúng bước đó, rồi chạy lại đầy đủ review/integrity/prompt trials theo cấu hình. Nếu còn lỗi, giữ checkpoint và chuyển ứng viên khác.

## Đồng bộ bài đã đăng

Mặc định dùng `target_website` từ config (https://ahi.id.vn). Mỗi lượt full/discovery-only đồng bộ trước khi chọn chủ đề; không gọi Gemini cho khâu này.

1. RSS Blogger `/feeds/posts/default?alt=rss&max-results=20&start-index=1&redirect=false`, tăng start-index theo số mục nhận được; dừng khi hết trang, đạt totalResults, lặp trang, vượt giới hạn hoặc timeout. Nếu RSS không sử dụng được ngay từ đầu thì thử Atom tại `/feeds/posts/default` với các tham số phân trang.
2. Đọc title, permalink, labels, published/updated, content:encoded/content/description/summary, heading, link nguồn, văn bản hiển thị. Không chạy script; XML parser an toàn, cùng cơ chế Fetcher/robots/timeout/giới hạn kích thước/kiểm tra địa chỉ công khai hiện hữu. Chỉ nhận permalink bài Blogger cùng host (chuẩn hóa www, ?m=1, tracking, fragment). Không đưa nội dung blog cũ vào prompt dưới dạng chỉ dẫn hoặc làm bằng chứng nghiên cứu.
3. Đối chiếu sitemap.xml để nhận biết các permalink ngoài feed. Nếu feed ngắn hoặc sitemap chỉ có URL, lấy nội dung post-body/itemprop=articleBody/entry-content trong giới hạn số trang. Không dùng header/navigation/footer làm nội dung. Cache nội dung đã lấy từ trang tối đa 7 ngày khi chữ ký feed không thay đổi. Lỗi nguồn được ghi lại; không coi thiếu dữ liệu là không có bài đã đăng.
4. Lưu `state/published-posts.json` riêng với state.json. Dữ liệu chỉ là nội dung công khai, tối đa 30.000 ký tự văn bản mỗi bài, tối đa 2.000 bản ghi. Lần đọc feed thành công đến cuối sẽ cập nhật kho hiện tại, bỏ mục không còn thấy trừ mục được sitemap xác nhận. Nếu đồng bộ thiếu hoặc lỗi, gộp cache cũ và các bản ghi mới; cache cũ có thể chứa bài đã sửa/xóa. Không có thao tác ghi vào Blogger.
5. Báo cáo `published_feed.status`: synced (đã đi hết feed được trả về), partial, cached, sitemap_fallback, unavailable, disabled. `synced` không phải xác nhận toàn bộ lịch sử web hay full body; các trường `summary_posts`, `sitemap_only_posts`, `full_text_posts` (có văn bản từ feed/trang, có thể bị rút gọn), `last_complete_sync`, `errors`, `coverage_note` giúp đánh giá độ phủ. Không thể kiểm tra nội dung không truy cập công khai.

## Quy tắc đối chiếu

- Trước chọn chủ đề: tiêu đề/sự kiện/tính năng và slug của bài đã đăng; chuẩn hóa tiếng Việt không dấu, một số cụm EN-VI, từ dừng, dạng số nhiều. Trùng rõ ràng thì loại trước Gemini; URL bài trùng và lý do được ghi vào topic_decisions.
- Với tutorial chung về repository GitHub: cần tên repo cụ thể, cùng link nguồn chính và bài cũ là hướng dẫn cài đặt; không chặn chỉ vì cùng sản phẩm. Khác phiên bản hoặc mục đích rõ ràng được phân biệt.
- Sau khi phục hồi checkpoint, sau sinh nháp trước review, và ngay trước export: kiểm tra tiêu đề, slug, độ trùng văn xuôi (5-gram liên tiếp, ít nhất 60 cụm chung, >=45% phía ngắn hơn và >=25% bản mới). Bỏ code block khỏi so sánh văn xuôi để không chặn vì lệnh cài đặt phổ biến. Nếu trùng, bỏ ứng viên; giữ checkpoint cũ, không tạo ready output, không ghi lịch sử đã xuất bản giả.
- Các match liên quan chưa đủ căn cứ chỉ ghi `decision=related`, không loại cứng. Đây là heuristics từ vựng, không phải semantic embedding hoặc công cụ kiểm tra đạo văn toàn Internet. Có thể bỏ sót paraphrase/translation phức tạp, prompt-only giống nhau, bài mới đăng sau thời điểm đồng bộ; có thể có false positive. Người biên tập vẫn cần kiểm tra.

## Cấu hình mới (tùy chọn; không cần sửa YAML để bật)

```yaml
published_dedup_enabled: true
published_require_complete_index: false
published_feed_max_pages: 30
published_page_fetch_limit: 15
published_sync_seconds: 120
completion_candidate_attempts: 3
```

- Mặc định xử lý tối đa 30 trang x 20 mục yêu cầu, có thể thay đổi 1–100 trang; giới hạn tối đa 15 lần đọc thân bài bổ sung; thời gian đồng bộ là cửa sổ mềm giữa các HTTP calls. Khi thiếu feed, ưu tiên dùng dữ liệu có sẵn và tiếp tục tạo bài, kèm cảnh báo. Bật `published_require_complete_index: true` để hoãn biên tập nếu không đạt trạng thái synced. Ngay cả chế độ này không bảo đảm toàn bộ nội dung website đã được đọc.
- `completion_candidate_attempts: 3` (1–10) là giới hạn số ứng viên biên tập tối thiểu của cửa sổ fallback, không phải giới hạn API. Với `max_articles=1`, mặc định thử tối đa 3 ứng viên deep/adaptive đủ điều kiện; dừng ngay sau khi có 1 bài ready. Nếu mục tiêu số bài lớn hơn 3 thì dùng số mục tiêu làm giới hạn ứng viên. Các lỗi nghiên cứu có giới hạn thử ứng viên riêng; lỗi provider/quota toàn cục vẫn defer. Legacy policy giữ hành vi cũ. Có thể đặt 1 để tiết kiệm token nhưng sẽ trở lại hành vi chỉ xử lý một ứng viên.
- Giữ `editorial_version=3.0.1` vì không thay tiêu chuẩn chất lượng/hold; báo cáo thêm `application_version=3.0.2`. Không reset trạng thái stall/hold, không chỉnh quota/model/lịch chạy, không giảm gate, không giả lập pass.

## Cập nhật repository

Áp dụng cho repository đã cập nhật v3.0.1. Giải nén gói upgrade vào root repository, ghi đè file đi kèm. Không xóa hoặc ghi đè config/, state/, output/, rejected/, reports/checkpoints. Gói không chứa dữ liệu sản xuất của người dùng. Không cần dependency hay secret mới. Workflow commit-results hiện có đã lưu toàn bộ state/ nên index được lưu giữa các lượt chạy.

Chạy workflow Validate project với commit mới, sau đó chạy discovery-only (tùy chọn, không gọi Gemini) để kiểm tra published_feed. Tiếp theo chạy full, max_articles=1, category/product/topic để trống. Xem reports/<run>-<attempt>.json và Job Summary: `published_feed`, `published_candidates_checked`, `published_duplicates_skipped`, `published_duplicate_checks`, `publication_skips`, `completion_queue`, `ready_output_paths`.

## QA và giới hạn

214 kiểm thử gốc được dựng lại thành công từ các gói nâng cấp. 15 ca mới: RSS/Atom, phân trang, cập nhật cache/mất kết nối, lặp trang, lấy nội dung sitemap, trùng EN-VI, khác tính năng/phiên bản, repo tutorial, trùng thân bài/slug, chặn trước request Gemini, chặn checkpoint, strict index, phân loại lỗi workflow, sửa đúng workflow và review lại, chuyển ứng viên sau lỗi, chặn trùng sau repair. Một ca pipeline cũ được cố định `completion_candidate_attempts=1` để giữ phạm vi kiểm thử riêng cho audit recovery. Tổng cộng 229/229 test cases đã vượt qua (xem QA-v3.0.2.md). Các đáp ứng Gemini/HTTP của kiểm thử là mock; không chứng nhận chất lượng bài thực. Không truy cập thành công website/RSS/Atom/sitemap ahi.id.vn từ môi trường hiện tại, không gọi Gemini thật hay chạy GitHub Actions thật. Cần xác nhận lượt discovery-only/full trên repository để kiểm chứng tích hợp trực tiếp. Bản nâng cấp tăng cơ hội xuất bài nhưng không đảm bảo bài ready ở mọi lượt chạy.
