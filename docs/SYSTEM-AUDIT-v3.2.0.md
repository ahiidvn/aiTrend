# Rà soát hệ thống AI Trend & Blog Intelligence — v3.2.0

## Kết luận và phạm vi

Rà soát mã nguồn từ gói `AI-Trend-Blog-Intelligence-v3.1.1-complete-code-upgrade.zip`, đối chiếu báo cáo thực tế `52590519831-1.json` và lịch sử xử lý. Báo cáo thực tế này vẫn chạy **v3.1.0**, không phải v3.1.1. Không suy diễn rằng v3.1.1 đã thất bại trên Gemini. Phạm vi kiểm tra: thu thập, lựa chọn chủ đề, kế hoạch viết, độ sâu, sửa bản nháp, kiểm chứng, chất lượng, thử prompt, đóng gói và xuất bài. Không có bản hiện hành của `.github/`, cấu hình sản xuất, credentials hay nội dung đầy đủ của các checkpoint trong lượt chạy đó; không xác nhận trực tiếp được cấu hình hoặc hành vi của runner thật.

Mục tiêu chính: hoàn thành bài mới có giá trị thực tế trong một lượt chạy độc lập, thay vì liên tục tạo bản nháp ngắn rồi sửa toàn bài. Không hạ các điều kiện kiểm chứng để tăng số lượng output.

## 1. Bằng chứng từ lượt chạy đã gửi

- 40 nguồn kiểm tra, 36 thành công, 23 chủ đề đủ điều kiện; 25 yêu cầu API, 24 thành công, 180.318 token được báo cáo; không có bài ready. Không đủ căn cứ quy lỗi cho thiếu quota.
- Ba ứng viên được chọn đều là repository với nguồn chính duy nhất. Bản nháp ECC, DeepSeek Harness, Caveman bắt đầu lần lượt 756, 734, 520 đơn vị văn xuôi, dưới ngưỡng 1.500. Đây là bộ đếm token từ vựng Unicode của ứng dụng, không phải số từ theo phân đoạn ngôn ngữ tiếng Việt.
- ECC có 1.728 đơn vị văn xuôi và sáu mục đạt chiều sâu nhưng vẫn báo thiếu lệnh cài đặt cụ thể. Không có toàn bộ bài để xác định lệnh nào thực sự bị bỏ qua.
- DeepSeek Harness có kết quả đo văn xuôi 1.403 ở depth và 1.521 ở content audit; còn lỗi lệnh, URL/HTML và độ dài. Caveman có 1.393 đơn vị và thiếu thông báo giới hạn xác minh độc lập.
- Cả ba có score null và chưa tới kiểm duyệt cuối. Việc tăng điểm chất lượng hoặc thêm một lần chấm điểm không giải quyết các lỗi tiền kiểm.

## 2. Các điểm yếu và giải pháp

| Mức | Phát hiện | Xử lý trong v3.2.0 |
|---|---|---|
| Cao | Sinh toàn bộ Article một lần khiến kế hoạch và độ dài các mục thường thiếu. Hệ thống tiêu tốn nhiều lần mở rộng. | `drafting.py`: Blueprint xác định góc nhìn, câu hỏi độc giả và đóng góp riêng từng mục. Sinh theo nhóm hai mục, đo ngay từng phần, giữ các mục hợp lệ và thử lại slot thiếu hoặc yếu. Fallback toàn bài chỉ khi không có khung/mục sử dụng được, trong cùng lượt chạy. |
| Cao | `depth.py` và `content_audit.py` đếm văn xuôi không nhất quán. Deficit có thể dương vì mục ngắn nằm trong số mục được phép chưa phát triển đầy đủ. | Dùng cùng bộ tách đoạn ở deep/adaptive; deficit phản ánh các thiếu sót bắt buộc. Giữ số mục, tỷ lệ mục phát triển, ngưỡng văn xuôi, đoạn quá mỏng và đánh giá ngữ nghĩa. |
| Cao | Bộ nhận diện lệnh không bao phủ đầy đủ các CLI agent. Sửa lỗi có thể thêm bước thay vì sửa bước command hiện hữu. | `depth.py`, `source_context.py`: nhận dạng slash command thông dụng, inline code và giữ đoạn nguồn kỹ thuật khi có repository. Ưu tiên sửa bước hiện có; không tạo lệnh giả hoặc tự thực thi lệnh bên ngoài. Nhận diện cú pháp không chứng minh lệnh đúng hoặc chạy được. |
| Cao | URL mẫu localhost trong mã có thể bị đánh đồng với liên kết chưa duyệt. | `editorial.py`: phân biệt mã literal với nội dung liên kết. Chỉ cho phép địa chỉ loopback chính xác trong code/prompt theo điều kiện an toàn, không cho phép credentials, không tự gọi URL, không mở whitelist cho địa chỉ mạng nội bộ hoặc URL ngoài nguồn. |
| Cao | Bản vá trả cả bài có thể làm mất phần đã đạt; lỗi API cục bộ dễ làm gián đoạn quá trình. | `local_completion.py`, `main.py`, `semantic_completion.py`: sửa cục bộ từng mục/bước; nếu đánh giá ngữ nghĩa chưa đạt, chỉ yêu cầu tối đa ba khối nội dung. Giữ phần đã tốt; kiểm tra lại toàn bộ tiêu chí, digest và prompt trial. Lỗi quota/provider toàn cục vẫn được báo trung thực. |
| Cao | Một số điều kiện xuất bài dựa vào dữ liệu review đã lưu. Rủi ro review không còn đúng với bản cuối. | `main.evaluate`, `editorial.export`: lưu digest của bài được chấm; kiểm tra khớp bản cuối, schema review, điểm tính lại, các điểm sàn, evidence, độ sâu và trial theo đúng bước; kiểm duyệt integrity phải khớp digest. Không dùng điểm tự khai để thay thế kiểm tra. |
| Trung bình | Liên kết repository khác có thể bị xem là nguồn liên quan chỉ do trùng từ. `product` của repo có lúc là tên nhóm nguồn. | `selection.py`: yêu cầu quan hệ repository rõ ràng với anchor khác loại, định danh theo owner/repo; giữ kiểm tra độ liên quan. Hạn chế sai nguồn, đổi lại có thể bỏ sót một số nguồn liên quan thật. |
| Trung bình | Alias `blog.github.com` khác `github.blog` trong danh mục nguồn khiến nguồn GitHub Blog có thể bị phân loại sai. | `collect.py`: chuẩn hóa hai host chính xác trong ánh xạ nguồn đã khai báo; không cấp tin cậy cho subdomain tùy ý. Đây là quy tắc nhận diện nguồn, không phải kiểm chứng trực tiếp quyền sở hữu hay mọi bài viết. |
| Trung bình | Cả ba ứng viên đầu cùng dạng nguồn dễ gặp một nhóm lỗi. | `selection.diversify_attempts`: giữ ứng viên đứng đầu; đưa một ứng viên khác nhóm bằng chứng lên làm phương án dự phòng nếu có tín hiệu hiện tại phù hợp. Không đưa chủ đề lưu từ lượt cũ vào. Báo riêng discovery_rank và execution_rank. |
| Trung bình | Preview có thể lỗi khi nguồn chưa hợp lệ, hoặc giữ preview cũ sau một bản sửa không an toàn. | `_record_progress`: chỉ tạo preview từ dữ liệu kiểm tra được; xóa preview không còn hợp lệ; giữ checkpoint để kiểm tra. |
| Trung bình | Bài đơn nguồn thiếu thông báo giới hạn dẫn đến từ chối không cần thêm AI. | `local_completion.py`: thêm thông báo đúng theo chính sách nguồn thực tế, không tuyên bố đã xác minh độc lập. Đánh giá cuối vẫn bắt buộc. |
| Trung bình | Gói cũ thiếu tài liệu ví dụ v2.7 mà 5 test kế thừa đọc. | Bổ sung tài liệu gốc từ gói v2.7; đóng gói toàn bộ module, prompt, test và fixture cần thiết. |
| Trung bình | Chạy nhầm phiên bản/commit có thể tiêu tốn quota trước khi phát hiện. | Báo version, SHA checkout thực tế và SHA event riêng. `AI_TREND_EXPECTED_VERSION` tùy chọn chặn nhầm phiên bản ở validate/full trước yêu cầu API. |

## 3. Quy trình chuẩn mới

Quét nguồn hiện tại → chống trùng với lịch sử đã tạo và chỉ mục RSS → xếp hạng và chọn ứng viên → nghiên cứu và kiểm chứng trước viết → lập Blueprint → sinh từng nhóm mục → sửa đúng mục thiếu trong lượt chạy → kiểm tra cục bộ → đánh giá bài → thử prompt (khi có yêu cầu) → sửa ngữ nghĩa có giới hạn → kiểm duyệt cuối → xác nhận bản cuối và xuất Markdown/HTML.

Khung bài phải trả lời các câu hỏi khác nhau của độc giả. Prompt không bắt buộc một khuôn cố định; bài giới thiệu sản phẩm không bị ép đưa vào prompt AI giả tạo. Phân biệt khuyến nghị của người viết, thông tin chính thức, thông tin chưa được xác minh và ví dụ minh họa; không gán trải nghiệm giả cho aHí. Độ dài là điều kiện kỹ thuật tối thiểu chứ không thay thế lập luận hoặc ích lợi thực tế.

Chỉ `ready_output_paths` của lượt hiện tại là bằng chứng xuất bài tự động. Checkpoint là tài liệu kiểm tra, không phải bài xuất bản. Các bản nháp cũ không được đọc ở `fresh_only`. Chỉ mục bài đã đăng, lịch sử đã tạo và quota được giữ nhằm chống trùng và tôn trọng giới hạn API.

## 4. Triển khai và tiêu chí nghiệm thu

Giải nén gói đầy đủ vào thư mục gốc repository, ghi đè các file tương ứng, giữ nguyên config sản xuất, state, output, reports, rejected, workflow, secrets và model profile. Bổ sung các khóa sau nếu muốn khai báo rõ; không thay toàn bộ settings bằng cấu hình fixture.

```yaml
editorial_run_policy: fresh_only
fresh_discovery: true
editorial_depth_profile: deep
prompt_format_policy: adaptive
draft_generation_policy: section_first
completion_candidate_attempts: 3
```

Trong `env` của job hiện hành có thể thêm `AI_TREND_EXPECTED_VERSION: "3.2.0"`. Commit cả file mới, chạy validate trên commit mới; kiểm tra SHA thực tế. Chạy `full`, `max_articles=1`, các bộ lọc để trống. Không dùng re-run của commit cũ làm bằng chứng cập nhật.

Kiểm tra báo cáo: `application_version`, `git_sha`, `draft_generation_policy`, `topic_decisions`, `draft_section_attempts`, `drafting_contracts`, `drafting_fallbacks`, `quality_gate_results`, `ready_output_paths`. Các trường về drafting chỉ xuất hiện khi thực sự tới giai đoạn tương ứng. Bài ready có điểm đúng ngưỡng cấu hình, kiểm duyệt tính toàn vẹn và digest của bản cuối; kiểm tra đúng cặp article.md/article.html trong thư mục của run mới. Không đếm output cũ trong artifact tổng hợp.

Nếu run thật vẫn không ra bài, lưu báo cáo JSON, cấu hình đã ẩn thông tin nhạy cảm, `local_preflight_result.json`, `best_revision.json` hoặc rejected draft, review/trial tương ứng. Chỉ phân tích chúng để tìm lỗi logic, không nạp nội dung đó để viết bài của lượt mới. Phân biệt không có chủ đề đạt bằng chứng, lỗi provider, thiếu kết quả nghiên cứu, lỗi cục bộ, đánh giá nội dung âm tính và lỗi xuất file.

## 5. Những giới hạn còn lại

- Không có Gemini API key hoặc runner sản xuất trong môi trường kiểm tra. Không thực hiện live request, không xác nhận SDK phản hồi đúng schema mới, không đo chi phí/token hoặc tốc độ thật. Sinh theo từng nhóm mục có thể tăng số lượt API ở bài mà toàn bài vốn đã đạt ngay; kỳ vọng giảm viết lại không phải kết quả benchmark sản xuất.
- Điểm chất lượng và kiểm duyệt ngữ nghĩa vẫn dùng AI, không thay thế xác minh độc lập của con người. Không chứng minh chất lượng thực bằng dữ liệu mô phỏng. Prompt dành cho công cụ bên ngoài chưa thể chạy thật vẫn phải ghi rõ chưa thử và kiểm tra thủ công. Không tuyên bố đã dùng sản phẩm hay đạt hiệu suất nếu không có bằng chứng.
- Free Tier, quota, model availability phải được xác nhận bằng tài khoản và cấu hình thật. Không thay đổi chúng trong gói này. Khi API không khả dụng, hết quota, thiếu dữ kiện hoặc bài không đạt, hệ thống có thể trả 0 ready; đây là hành vi đúng, không đưa bài chưa kiểm duyệt vào output.
- Xếp hạng trend phụ thuộc tín hiệu thu thập được, không khẳng định volume tìm kiếm hoặc độ hot nếu không có dữ liệu. RSS và thuật toán tương đồng từ vựng không bảo đảm phát hiện mọi bản diễn đạt lại; cache có thể không phản ánh mọi bài đã đăng nếu feed lỗi.
- Chưa có workflow và cấu hình sản xuất hiện hành để xác nhận ref checkout, thời gian job, dependency lock và việc commit/upload output. Không ghi đè chúng bằng giả định. Chỉ số git_sha hỗ trợ xác minh phiên bản thực thi. Gói này là mã nâng cấp hoàn chỉnh, không phải toàn bộ repository có cấu hình sản xuất.
