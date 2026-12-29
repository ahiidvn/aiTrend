# v2.7 — Editorial Depth & Production Prompt Workflow

## Vấn đề được sửa

Bài MoneyPrinterTurbo v2.6 do người dùng cung cấp có 679 đơn vị từ văn xuôi (không gồm metadata, citation, code/prompt, heading hoặc danh sách). Sáu mục chính lần lượt có 77, 64, 70, 64, 123, 119 từ và mỗi mục chỉ một đoạn. Ba prompt gồm 43, 42, 40 đơn vị từ, thực chất yêu cầu thao tác. Tiêu đề hứa hướng dẫn cài đặt repository nhưng không có lệnh thực thi cụ thể. Bài đã được v2.6 chấp nhận; đây là lỗi chuẩn biên tập và độ sâu, không phải lỗi quota hoặc thiếu file output. Bản kiểm tra `v27-sample-audit.json` được bàn giao riêng, không ghi bài người dùng vào source/test fixture.

## Chính sách mặc định

| Dạng bài | Tối thiểu văn xuôi | Mục tiêu | Số mục tối thiểu | Mục phát triển đầy đủ tối thiểu |
|---|---:|---:|---:|---:|
| Tutorial, practical workflow, problem/solution, best practices, prompt guide/workflow | 1500 | 2000 | 6 | 5 |
| Phân tích, giải thích, đánh giá, so sánh, giới thiệu | 1350 | 1800 | 5 | 4 |
| Tin AI, tính năng mới, tips | 1000 | 1400 | 5 | 4 |

Nếu `min_article_words` hiện có lớn hơn ngưỡng mặc định, dùng giá trị lớn hơn. Đếm Unicode word tokens (tiếng Việt là đơn vị cách từ, không phải từ theo nghĩa ngôn ngữ học). Số mục phát triển cần đạt ít nhất 2/3 số mục thực tế, không ít hơn mức trong bảng. Mỗi mục phát triển cần 2 đoạn từ 35 đơn vị từ trở lên và tổng văn xuôi 140/135/110 đơn vị từ theo dạng bài. Một số mục phụ có thể ngắn hơn nhưng không được là heading/đoạn tóm tắt rỗng. Số đo là điều kiện chống dàn ý, không tự chứng minh chiều sâu. Giữ toàn bộ điểm sàn và ngưỡng 90/100 cũ.

`editorial_depth_profile` mặc định `deep` nếu không khai báo trong `config/settings.yaml`. Profile `legacy` được dùng rõ ràng trong fixture kiểm thử hồi quy để giữ hợp đồng v2.6 của các test không liên quan; không cấu hình legacy cho production nếu muốn chuẩn mới. Không cần sửa config production.

## Kiến trúc

- `prompts/editorial_depth.md`: hướng dẫn diễn đạt, phát triển luận điểm, ví dụ xuyên suốt, cơ chế và phản biện; giới hạn bằng chứng, định dạng sáu trường prompt.
- `src/depth.py`: đo từng đoạn/mục, ngưỡng theo thể loại, đặc tả AI prompt, ngữ cảnh workflow, thiếu lệnh khi tiêu đề hứa cài đặt repository. Tách code, danh sách, bảng, heading khỏi văn xuôi.
- `src/completion.py` / `prompts/depth_completion.md`: thay đúng các mục còn thiếu (tối đa 3 mục trong một patch), bổ sung tối đa 2 mục khi thiếu số mục, thay workflow nếu cần. Chỉ chấp nhận patch khi giảm deficit, không làm mất lượng văn xuôi, không giảm số mục đã phát triển hoặc phát sinh lỗi chặn mới. Lưu checkpoint và số đo trước/sau. Tối đa 3 vòng tiến bộ mỗi giai đoạn, dừng sớm khi không cải thiện; đây là giới hạn vòng chỉnh sửa, không phải giới hạn quota.
- `src/collect.py` / `src/source_context.py`: giữ dấu cách/dòng lệnh trong pre và đưa các passage kỹ thuật có thật từ nguồn đã thu thập vào prompt kỹ thuật khi ngân sách cho phép. Chưa bổ sung cơ chế truy cập toàn bộ repository; nguồn có thể thiếu chi tiết. Không bịa lệnh, cổng, file cấu hình hay API. Nếu nguồn không đủ, thu hẹp phạm vi bài hoặc loại.
- `src/editorial.py`: URL trong code/lệnh chỉ cho phép URL nguồn đã cung cấp hoặc clone URL đúng repository; link ngoài code vẫn được kiểm soát như cũ. Tách nhãn lệnh, thao tác và prompt trong Markdown/HTML. Không coi lệnh kỹ thuật trùng tài liệu là sao chép văn xuôi.
- `src/integrity.py` / `src/schemas.py`: kiểm định từng block diễn giải và workflow, trích đoạn 10–50 từ từ chính bài, nhận xét cụ thể, trạng thái và mục thiếu; đối chiếu từng câu hỏi `ResearchBrief.must_answer`. Không chấp nhận audit thiếu ID, excerpt không có thật hoặc câu hỏi chưa trả lời. Export kiểm tra lại depth, audit và digest bài cuối. Đây vẫn là đánh giá ngữ nghĩa do model hỗ trợ; không thể chứng minh mọi nhận định đúng.
- `src/main.py`: bổ sung kiểm tra và hoàn thiện từng mục trước khi chấm điểm; dùng prompt theo giai đoạn và chỉ gửi feedback cần thiết ở vòng sửa để giảm dữ liệu lặp. Không bỏ các lỗi fact-check, integrity hoặc depth. Không thay đổi model pool, lịch chạy, nguồn config và quota.

## Prompt có thể sử dụng

Prompt AI tối thiểu 180 đơn vị từ nội dung, mục tiêu 260–450; 6 nhãn chính xác `[CONTEXT]`, `[INPUT]`, `[TASK]`, `[CONSTRAINTS]`, `[OUTPUT]`, `[QUALITY CHECK]`. Có biến `[INPUT: meaningful_name]`, yêu cầu tối thiểu nội dung ở từng trường, ví dụ đầu vào, artifact, tiêu chí nghiệm thu và handoff. Prompt guide cần ít nhất 3 prompt AI thật (workflow ít nhất 4 bước), prompt workflow cần ít nhất 4 prompt AI thật. Không bắt command/action dài 180 từ; kiểm tra ngữ cảnh và nghiệm thu bên ngoài lệnh. Bộ prompt mẫu gồm 4 artifact cho video, do trợ lý viết, chưa chạy Gemini hoặc phần mềm dựng video. Không khẳng định tích hợp MoneyPrinterTurbo.

## Triển khai và đọc báo cáo

1. Sao lưu repository nếu cần. Giải nén ZIP v2.7 vào thư mục gốc của repo đang dùng v2.6; ghi đè những file có trong ZIP.
2. Không đổi API key, models.yaml, rate limits, lịch chạy, nguồn, settings production, state hoặc thư mục output. Gói upgrade không chứa chúng.
3. Commit; chạy **Validate project (no Gemini quota)** mới; sau đó chạy **AI Trend & Blog Intelligence**, `mode=full`, `max_articles=1`, chọn `category=prompts` nếu muốn thử bộ prompt mới. Để trống topic/product để chọn chủ đề chưa viết; muốn viết chủ đề cụ thể chưa xuất thì điền bộ lọc tương ứng.
4. Kiểm tra `output/.../article.md`, `article.html`, `quality-report.md`, `quality-report.json`. Báo cáo mới có `content_audit.depth`, `writing_contract.depth_measurement`, `integrity_audit.depth_checks`, `integrity_audit.answer_checks`, `depth_completion_attempts` trong run report. Nếu bài chưa đủ: kiểm tra `rejected` và checkpoints. Không ép export bài lỗi.
5. Đọc lại từng mục như độc giả, thử prompt bằng dữ liệu minh họa, đối chiếu tài liệu/lệnh và kiểm thử trước khi đăng. Bài đã xuất từ v2.6 không tự viết lại: chống trùng, lịch sử và state giữ nguyên. Không xóa lịch sử chỉ để viết lại; biên tập riêng bài cũ hoặc chọn góc khác nếu phù hợp. Bản v2.7 nâng tiêu chuẩn, có thể cần thêm request/vòng chỉnh sửa và không bảo đảm mỗi run đều có bài.

## Xác minh

185 tests pass (171 kiểm thử hồi quy với fixture legacy tách biệt + 14 ca v2.7 dùng deep/kiểm tra chức năng liên quan). Kiểm tra thực tế file MoneyPrinterTurbo bằng code mới: 5 nhóm lỗi chặn, 0/6 mục phát triển đủ. Test end-to-end mô phỏng Gemini xác nhận xuất MD/HTML sau deep patch và audit; test reviewer giả lập 100 điểm nhưng bài sơ sài vẫn không xuất. Kiểm tra cấu trúc prompt mẫu, xác nhận đoạn lệnh được bảo toàn, từ chối URL không có căn cứ. Chưa chạy live API thật hoặc GitHub runner. Không có API key thực tế và không thay mặt người dùng đăng Blogger. Không bảo đảm độ nguyên bản trên toàn bộ Internet.
