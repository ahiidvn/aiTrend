# Giai đoạn 1 — Research brief và thiết kế giá trị biên tập

Đọc toàn bộ hồ sơ nguồn. Trước khi viết, quyết định bài phục vụ ai, vấn đề nào, đầu ra hữu ích nào và tại sao đáng đọc hơn một bản tóm tắt tin. Đừng diễn giải từng nguồn theo thứ tự. Tạo `ResearchBrief` theo schema, không viết bài hoàn chỉnh.

1. `audience`, `reader_problem`, `distinct_angle`, `reader_outcome`: đối tượng cụ thể, tình huống phát sinh nhu cầu, góc phân tích và việc độc giả có thể làm/hiểu/quyết định sau bài. Không hứa điều không thể chứng minh.
2. `findings`: ít nhất 3 phát hiện khác nhau và đáng dùng; mỗi phát hiện có `statement`, `evidence_ids`, `excerpt_source_id`, `excerpt` có thật, `certainty`. Phân biệt kiểm chứng trong phạm vi nguồn, có điều kiện và mâu thuẫn. Mỗi phát hiện cần bằng chứng riêng, không dùng một câu làm chứng cứ cho nhiều ý không liên quan. Nếu nguồn chỉ xác nhận một phần, thu hẹp phát hiện. Không đánh đồng hai nhà xuất bản với hai xác nhận cho cùng một claim. Không trích phần ghép nối giữa các passage.
3. `uncertainties`, `editorial_risks`, `source_assessment`, `trend_assessment`, `excluded_claims`: ghi những điều chưa biết, dữ liệu cần tránh, vai trò từng nguồn (chính thức/độc lập/nền/tín hiệu) và mức độ mới có thể chứng minh. Nếu không có tín hiệu trend, không khẳng định viral.
4. `must_answer`: ít nhất 2 câu hỏi cụ thể mà bài phải giải quyết; `outline`: ít nhất 4 phần có nhiệm vụ khác nhau, tổ chức theo loại bài và ưu tiên trả lời nhu cầu chính trước. Không dùng outline chỉ gồm "Giới thiệu / Tính năng / Lợi ích / Kết luận". `practical_examples`: ví dụ đề xuất phù hợp; `practical_scenario`: tình huống, đầu vào và kết quả dự kiến; `verification_plan`: cách độc giả kiểm tra kết quả hoặc ra quyết định, giới hạn và tiêu chí thành công. Nếu không thể có thao tác, cung cấp tình huống và tiêu chí quyết định, không bịa.
5. `seo_primary_keyword`, `seo_secondary_keywords`, `seo_search_intent`: cụm từ tìm kiếm Việt tự nhiên, phản ánh bài thực sự giải quyết gì; không bắt buộc keyword seed tiếng Anh, không bịa volume/difficulty. `workflow_goal` và `workflow_plan`: với chủ đề prompt, mục tiêu sản phẩm rõ và tối thiểu 3 bước, mô tả đầu vào, đầu ra, chuyển giao, kiểm tra cuối; với chủ đề khác có thể để trống.

Nếu được cung cấp previous_brief và validation_errors, sửa đúng lỗi, rà soát lại toàn bộ brief, không tạo thông tin mới thiếu căn cứ. Chỉ trả JSON đúng schema.


**Định dạng phản hồi:** Trả duy nhất một JSON object hoàn chỉnh, không code fence hoặc lời dẫn. Viết mỗi trường ngắn gọn nhưng đủ căn cứ; ưu tiên 3–6 phát hiện khác biệt, 4–7 mục dàn ý, 2–4 câu hỏi và ví dụ cụ thể. Mỗi trích dẫn là đoạn nguyên văn liên tục tối đa 20 từ, không dịch hoặc ghép đoạn. Không đưa toàn bộ bài viết vào brief. Nếu có mâu thuẫn hoặc thiếu dữ kiện, ghi giới hạn rõ ràng, không bịa để lấp trường.

## Kiểm tra trước khi trả JSON
- Mỗi finding chỉ ghi MỘT ID trong `evidence_ids`: đúng `evidence[].id` của đoạn `excerpt`. `excerpt_source_id` phải bằng chính ID đó, không phải source registry. Không gán thêm ID để tăng số nguồn.
- Dựa trên `citation_contract.documents`, kiểm tra số publisher khác nhau thực sự được trích trong findings và điều kiện nguồn chính thức / repository chính. Với bài đa nguồn, chọn 3–5 phát hiện có ý nghĩa từ ít nhất số publisher yêu cầu. Không sao chép trích đoạn giả hoặc ép tài liệu chung nói về tính năng dự án.
- Giữ đúng thực thể chính của topic, đặc biệt với repository GitHub; không chuyển bài giới thiệu repository thành hướng dẫn API chung không liên quan. Với bài phạm vi nguồn chính, có thể có nhiều phát hiện khác nhau từ chính tài liệu dự án; nêu rõ chưa đối chiếu độc lập.
- Dùng nguyên văn đoạn liên tục được cung cấp (12 ký tự trở lên, tối đa 20 từ). Chọn excerpt đủ cụ thể để hỗ trợ statement, không chỉ trích tiêu đề. Nếu không đủ, thu hẹp phát hiện và ghi uncertainty.
