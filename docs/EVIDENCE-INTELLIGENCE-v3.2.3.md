# v3.2.3 — Evidence-driven Editorial Intelligence

Nguồn yêu cầu: QA đối với bài Google AI 2026, report `52694167907-1`, state(10), published-posts(1). Thay thế quyết định kiểm duyệt quá tổng quát bằng đối chiếu rủi ro theo từng đoạn; không xây thêm một vòng chấm điểm chung. Các cổng chất lượng, điểm sàn, chính sách free tier và fresh-only giữ nguyên. Số mục được nới linh hoạt trong phạm vi định sẵn, không hạ sàn độ sâu văn xuôi. Gói overlay đầy đủ src/prompts/tests/docs/README, không phải repository standalone.

## Flow

1. Quét mới, đồng bộ RSS và xếp hạng; gom các bản tổng kết cùng nhà xuất bản có ít nhất hai bằng chứng chung. Giữ các tín hiệu mới quan sát được và phân biệt new discovery, current interest, hot trend.
2. Bổ sung tài liệu liên kết hợp lệ (tối đa 2 tài liệu repository, 4 tài liệu chính thức ngoài repository, trong giới hạn max_research_sources). Không chạy mã, không tạo nguồn từ URL do mô hình bịa. Lưu snapshot text nguồn đã thu thập; các đoạn quan trọng được đưa vào context cùng passage ID.
3. Brief, đối chiếu findings và scope. Nếu phát hiện đề xuất sử dụng sản phẩm bị giới hạn, sửa phạm vi đúng một lần. Nếu vẫn xung đột, không viết tiếp ứng viên đó. Không tự gán sự kiện ngày phát hành theo ngày đăng bài.
4. Blueprint có minimum/preferred/maximum sections, retry thấy lý do và blueprint trước đó. Viết theo mục; hoàn thiện nội dung hữu ích, không chấp nhận đoạn bổ sung gần trùng. Fallback vẫn được ghi rõ, không giả vờ section-first thành công.
5. Final quality review gồm 6 quyết định cũ và hai tập phán quyết bắt buộc: risk_checks, related_checks. Rủi ro có ID ổn định theo đoạn văn của bản thảo cuối, source_id và excerpt thật hoặc passage ID. Các kết luận contradicted/insufficient không được biến thành PASS. Mỗi bài liên quan cần giải trình đóng góp mới. Các cặp đoạn nghi lặp được cung cấp cho reviewer đánh giá theo ngữ cảnh.
6. Sửa mục lỗi trong cùng lượt chạy, sau đó kiểm tra lại bài mới; final integrity đối chiếu toàn bộ bản cuối và danh sách rủi ro, thử prompt khi áp dụng. Export kiểm tra lại digest, cổng deterministic và quyết định review trước khi tạo đồng thời article.md và article.html. Nguồn tham khảo nằm ở cuối bài.
7. Nếu không đạt, chuyển ứng viên mới trong giới hạn hiện tại. Không lưu việc chưa hoàn thành vào pending để lượt sau viết lại. Snapshot và rejected chỉ phục vụ audit.

## Mapping yêu cầu QA

| ID | Thay đổi | Giới hạn còn lại |
|---|---|---|
| DEV-01 | evidence_release, source_context, evidence snapshots | Đoạn nguồn được thu thập, chưa phải knowledge graph đầy đủ |
| DEV-02 | Danh sách rủi ro độc lập với claims của writer, kiểm tra ID/đoạn nguồn/số đo | Không bao phủ mọi khẳng định ngầm; cần reviewer ngữ nghĩa |
| DEV-03 | Risk/related decisions không bù bằng điểm, kiểm tra lại khi export | Không chứng nhận độc lập sự thật |
| DEV-04 | Điều kiện truy cập từ nguồn, sửa scope trước viết; nhận diện suy diễn token/chi phí/độ trễ | Từ khóa và tên thực thể, không truy vấn entitlement người đọc |
| DEV-05 | Đọc tài liệu chính thức liên kết ngoài GitHub | Không tìm kiếm mở trên Internet; không có link thì không tự bịa |
| DEV-06 | Khung mục linh hoạt, retry có lỗi cụ thể | Vẫn giữ fallback có báo cáo |
| DEV-07 | Kiểm tra đoạn bổ sung gần trùng và gợi ý lặp ý | Không phát hiện mọi diễn đạt đồng nghĩa |
| DEV-08 | Reviewer đánh giá luận đề, đối chiếu, đóng góp mới, điều kiện áp dụng | Tính nguyên bản ngữ nghĩa do mô hình đánh giá, không bảo đảm toàn Internet |
| DEV-09 | Nghiệm thu khả thi trước viết và trong final review | Không chạy mọi công cụ/CLI, không giả vờ đã dùng sản phẩm |
| DEV-10 | Related posts theo tên sản phẩm nhiều từ, kiểm tra các mục bài tổng hợp | Không phải embedding/semantic search toàn bộ corpus |
| DEV-11 | Chỉ rõ block/field/line lỗi định dạng; repair không tiến triển có lý do | Chưa tái hiện chính xác DeepSeek vì thiếu bản thảo rejected |
| DEV-12 | Trạng thái machine_reviewed/rejected, publication unconfirmed/rss_observed | Human approval/rejection cần tác vụ biên tập rõ ràng |
| DEV-13 | Hướng dẫn văn phong aHi, tránh câu máy móc và trải nghiệm bịa | Chưa có tập bài mẫu được aHi phê duyệt riêng; không tự huấn luyện bằng toàn bộ RSS |
| DEV-14 | Inline code giữ nguyên, code sample riêng, coverage đúng kiểu dữ liệu | Bounded crawl, feed/robots có thể thiếu; code sample chưa dùng làm embedding |
| DEV-15 | Gom cụm recap theo publisher và giao bằng chứng; giữ xếp hạng tín hiệu | Không phải clustering ngữ nghĩa tổng quát |
| DEV-16 | Nhãn blog, ngày nguồn riêng, related internal links nếu được cấu hình | Không gán release date khi nguồn chưa đủ |
| DEV-17 | Snapshot nguồn, risk/related/integrity chi tiết và digest | Không ghi secret, không log hội thoại ngoài phạm vi ứng dụng |
| DEV-18 | Giảm dữ liệu depth trùng lặp, sửa có mục tiêu, không thêm stage QA tổng quát | Có thể tăng context và số call khi cần nghiên cứu/repair; chưa đo quota/latency thực tế |

## State và vận hành

Không xóa history/quota. `review_state: machine_reviewed` không đồng nghĩa đã đăng. Entry cũ được ghi `legacy_generated` nếu thiếu trạng thái. Khi chủ blog từ chối bài cũ, có thể đổi đúng entry history của bài đó thành `review_state: qa_rejected` (hoặc `withdrawn`) sau khi xác minh title/topic_id/path; bài cũ không được phục hồi. Nếu topic xuất hiện thực sự trong scan mới, xử lý như ứng viên mới. RSS vẫn là guard độc lập với history. `editorial_attempts` là hồ sơ 200 lần xuất/loại gần đây, không phải hàng đợi.

Không tự chỉnh bài Google AI cũ hay gán QA rejected trong state sản xuất đi kèm. Không gửi state hay source snapshot cũ vào nguồn phát hiện mới. Cấu hình free tier và các biến GitHub Actions phải giữ nguyên; nếu có guard AI_TREND_EXPECTED_VERSION thì đổi thành 3.2.3.
