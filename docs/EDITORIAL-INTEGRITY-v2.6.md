# AI Trend & Blog Intelligence v2.6 — aHí Editorial Integrity

## Mục tiêu

Tạo bài tiếng Việt cho ahi.id.vn có luận điểm, phản biện, phân tích kỹ thuật và giá trị thực hành riêng. Nguồn là căn cứ để hiểu vấn đề, không phải dàn bài để dịch, ghép hoặc thay từ. Phong cách aHí do người dùng mô tả được lưu trong `prompts/ahi_editorial_voice.md`; không giả mạo trải nghiệm, dự án, benchmark, khách hàng hay lời khẳng định cá nhân chưa được cung cấp. Bài được hỗ trợ bởi AI và vẫn phải được chủ blog duyệt trước khi xuất bản.

## Nâng cấp từ v2.5

Giải nén gói overlay vào thư mục gốc repository đã cập nhật v2.5, ghi đè các file trong gói và commit. Không xóa hoặc thay thế `state`, `config`, `output`, `reports`, `rejected` hay quota. Giữ Gemini API key, danh sách model và GitHub Variables. Chạy **Validate project (no Gemini quota)** rồi **AI Trend & Blog Intelligence**, `mode=full`, `max_articles=1`. Để trống category/product/topic để khám phá tự động, hoặc lọc chủ đề cụ thể nếu muốn phục hồi bài gần hoàn thành. Không cần Python local để vận hành.

## Quy trình

1. Thu thập nguồn, phân loại chủ đề, kiểm tra trùng lặp và dựng research brief như v2.5. Kiểm tra document ID, đoạn trích liên tục, chính sách nguồn và phạm vi dữ kiện.
2. `prewrite_integrity`: đánh giá nghĩa của từng finding theo tài liệu, điều kiện, phiên bản, thời điểm, đối tượng, phủ định, số liệu và phạm vi. Giữ supported; thu hẹp qualified nhưng không đổi bằng chứng; loại unsupported, bổ sung vào excluded_claims. Kiểm tra lại độ phủ bằng chứng. Nếu không đủ, không viết bài đó. Lập editorial plan gồm thesis, reader decision, counterargument, tradeoff, original contribution, verification method.
3. Viết từ hồ sơ đã qua đối chứng, không viết theo trình tự nguồn. Từng dạng bài linh hoạt: phân tích AI, prompt nhiều bước, hướng dẫn lập trình, kiến trúc ứng dụng, automation. Minh họa dự kiến phải ghi rõ chưa thử. Không tạo dữ kiện để đủ độ dài. Giữ cơ chế targeted expansion, loại phần bổ sung gây lỗi mới.
4. Draft review, revision và final review. Giữ ngưỡng điểm/điểm sàn và các rule của v2.5; thêm kiểm tra trùng văn xuôi từ nhiều tài liệu, không chỉ từng đoạn sao chép dài. Sau khi bài đạt điểm và điều kiện cũ, thực hiện `integrity_final_review` với schema riêng, không đưa điểm review trước cho auditor. Kiểm tra toàn bộ claim ID, block ID, kể cả metadata, prompt và limitations. Đánh giá các tuyên bố chưa được ánh xạ, suy diễn quá phạm vi, dịch sát, ghép nguồn và trải nghiệm giả. Tìm đoạn văn thực sự thể hiện thesis, counterargument, conditional judgment và original contribution. Các anchor phải xuất hiện trong chính văn, khác nhau; original contribution phải thuộc block synthesis. Lỗi audit được đưa vào vòng repair hiện có và đánh giá lại.
5. Ready export yêu cầu `gate_passed`, audit đạt, không có lỗi, schema audit đầy đủ và hash SHA-256 của đúng Article JSON khớp báo cáo. Không dùng điểm hoặc audit cũ cho bản đã thay đổi. Bài chưa đạt được lưu rejected hoặc checkpoint tùy trạng thái; không tự động đăng Blogger.

Hai lượt AI bổ sung trong trường hợp một bài mới hoàn tất không có cache, lỗi hay sửa thêm (7 thay vì 5 lượt cơ bản). Model rotation và quota từng model không đổi; không thêm tổng cap. Bản phục hồi có thể ít lượt hơn; lỗi provider, thiếu nguồn và sửa bài có thể cần nhiều lượt. Không bảo đảm mọi lượt chạy có bài ready.

## Đọc kết quả

- `quality-report.md` và `.json`: điểm chất lượng, reader value, editorial plan, đối chứng finding, nhận xét claim/block, đoạn văn thể hiện lập luận, lỗi và gợi ý sửa, overlap và giới hạn.
- `research.json`: brief đã được rà soát, plan, mapping nguồn và dossier. Finding index trong plan chỉ mảng brief trước khi lọc; bản trước lọc nằm ở checkpoint `research_brief.json` hoặc `research_repair.json`. `verified_brief.json` là brief sau rà soát.
- `metadata.json`: `editorial_version=2.6`, `integrity_review_passed`, trạng thái `awaiting_human_review` nếu ready. Không coi cờ này là chứng nhận chính xác.
- Báo cáo run: `prewrite_integrity`, `integrity_reviews`, `quality_gate_results`, `ready_output_paths`, `rejected_output_paths`, `resumed_checkpoints`, `completion_attempts`. Checkpoint cho plan, brief, review và integrity audit dưới reports/checkpoints. Chỉ dùng article.md/html trong output sau khi kiểm duyệt người thật.

## Phạm vi chống sao chép và đối chứng

Giữ duplicate detection theo history/fingerprint của dự án và kiểm tra overlap nguyên văn 20 token của v2.5. Bổ sung phép đo phần văn xuôi trùng chuỗi 12 token liên tiếp (cộng vị trí khớp trên toàn bộ hồ sơ; không cộng trùng một vị trí), chặn khi có ít nhất 40 token trùng và chiếm từ 20% văn xuôi được đo. Code fence và payload workflow không tính vào phép đo mới, nhưng vẫn chịu quy tắc cũ và rà soát ngữ nghĩa. Đây là heuristic nội bộ, không phải điểm đạo văn hay SEO. Auditor đánh giá nguồn gốc ý tưởng, dịch sát và ghép dàn ý trong ngữ cảnh tài liệu nhận được; không có dịch vụ tìm kiếm đạo văn toàn Internet. Không khẳng định độc nhất hoặc chính xác tuyệt đối. Cần kiểm tra nguồn gốc, ngày/phiên bản, phép thử, giấy phép, tính năng/giá/giới hạn thật trước khi đăng. Tài liệu chính thức cùng một nhà xuất bản không phải đối chứng độc lập; chỉ có nguồn chính thì phải ghi rõ giới hạn. Không suy luận mức phổ biến từ stars thành số người dùng hay tốc độ tăng trưởng. Không hứa top Google.

## QA thực tế

- 171/171 pytest pass: 154 ca hồi quy được cập nhật để mô phỏng hai giai đoạn mới; 17 ca kiểm thử v2.6. Các verdict ngữ nghĩa trong test là dữ liệu giả lập, không phải đánh giá thực tế của Gemini.
- Kiểm tra thiếu/trùng ID, finding bị loại không được tính độ phủ, hạ phạm vi finding, xung đột không được tự nâng cấp, từ chối trước khi gọi writer, claim vượt phạm vi, block derivative, anchor giả/trùng, contribution không có synthesis, lỗi unmapped fact, overlap cộng nhiều nguồn, cấm dùng audit cũ, bài 100 điểm vẫn bị reject và repair thành công với đánh giá mới; xuất Markdown/HTML trong test.
- compileall, CLI validate, dry-run đã chạy thành công, 0 request API. Không gọi Gemini thật, không chạy GitHub Actions của người dùng. Môi trường test có Pydantic 2.13.5, Python và các thư viện hiện hữu; bleach 4.1.0 thấp hơn yêu cầu >=6.2, google-genai chưa cài, nên chưa xác nhận cài dependency và SDK thực tế trên runner. CI của repository vẫn cài requirements và pip check.
- Không kèm bài giả lập hoặc bài được chấm điểm giả vào gói upgrade. Gói chỉ chứa thay đổi mã nguồn, prompt, tests, tài liệu.
