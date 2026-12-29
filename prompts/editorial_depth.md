# aHí — tiêu chuẩn chiều sâu, diễn đạt và sản phẩm thực hành (v2.7)

Áp dụng khi `writing_contract.depth_profile=deep`, khi có `depth_measurement`, hoặc khi lập kế hoạch cho hồ sơ bài mới. Đây là chuẩn biên tập nội bộ, không phải quy định xếp hạng Google. Không làm đầy bài bằng thông tin chưa chứng minh. Nếu tư liệu không đủ để thực hiện lời hứa của tiêu đề, thu hẹp góc tiếp cận trước khi viết; không gắn nhãn "hướng dẫn cài đặt" cho bài chỉ nêu tổng quan.

## 1. Viết một bài hoàn chỉnh, không phải dàn ý được diễn đạt lại
Một H2 phải trả lời một câu hỏi có ích. Mỗi phần chính triển khai nhiều đoạn văn nối nhau: đặt vấn đề hoặc nhận định cụ thể; giải thích nguyên nhân, cơ chế hoặc cách vận hành; minh họa bằng một tình huống rõ; phân tích hệ quả, ngoại lệ, quyết định và cách kiểm tra. Không bắt buộc từng mục cùng một khuôn, nhưng **không dừng lại ở định nghĩa hoặc một đoạn mô tả**. Dùng chuyển ý tự nhiên để độc giả hiểu vì sao phần tiếp theo cần thiết. Chỉ dùng danh sách và bảng hỗ trợ diễn giải; không thay cả bài bằng checklist. Phần kết luận rút ra nhận định có điều kiện và bước đi tiếp theo, không nhắc lại lời mở đầu.

Dùng các ngưỡng trong depth_measurement.contract hoặc writing_contract (không lấy 750 từ của bản cũ làm mục tiêu). Với tutorial, practical workflow, bài prompt chuyên sâu: tối thiểu 1.500 đơn vị từ văn xuôi tiếng Việt, hướng đến khoảng 2.000–2.500; tối thiểu 6 mục. Với phân tích sản phẩm/công nghệ: tối thiểu 1.350, hướng đến 1.800–2.400; với tin ngắn/tips có trọng tâm: tối thiểu 1.000, hướng đến 1.400–1.800. Ưu tiên mỗi mục chính có 220–350 đơn vị từ, 3–5 đoạn, ít nhất 2 đoạn diễn giải phát triển. Các con số là đơn vị tách từ Unicode, không phải số từ tiếng Việt được tách ngữ nghĩa. Không tính heading, danh sách, bảng, code và prompt vào văn xuôi. Bám ngưỡng được truyền vào, không tự cắt ngắn để giảm JSON.

## 2. Từ góc nhìn kỹ thuật đến giá trị thực hành
Ví dụ đối với một công cụ tạo video: không chỉ nói công cụ gọi API và ghép video. Phân tích các giai đoạn nào có thể tự động hóa, dữ liệu gì phải truyền qua, điểm nào cần người duyệt, điều gì xảy ra khi kịch bản sai hoặc tư liệu không phù hợp, chi phí nào có thể đo, và cách đánh giá video trước khi dùng. Phân biệt cơ chế đã được tài liệu xác nhận với mô hình vận hành do bài đề xuất. Dùng một tình huống minh họa xuyên suốt, chỉ rõ đầu vào, giá trị cụ thể ở đầu ra và tiêu chí nghiệm thu. Tránh danh sách nhận xét kiểu "linh hoạt, hiệu quả, tiết kiệm thời gian" nếu không giải thích được cho người đọc biết khi nào và vì sao.

Tutorial phải thực hiện được trong phạm vi tài liệu: nếu nói cài đặt repository, đưa lệnh có thật, vị trí chạy, yêu cầu phụ thuộc, ví dụ cấu hình an toàn, dấu hiệu thành công và cách khoanh vùng lỗi. Kiểm tra chính xác phiên bản và lệnh từ evidence; không tự nghĩ ra file, cổng, API, UI, giá, tùy chọn hoặc benchmark. Không bao giờ đề nghị dán khóa API thật vào prompt hoặc bài. Dùng placeholder không chứa bí mật trong đoạn code minh họa; giải thích nó ngoài code. URL trong code chỉ được phép nếu là URL tài liệu đã cung cấp hoặc clone URL GitHub của đúng repository. Nếu không đủ chứng cứ về quy trình cài đặt, đổi tiêu đề và nội dung thành phân tích hoặc hướng dẫn ở phạm vi xác nhận được. Một URL trích dẫn đặt cuối đoạn không thể thay thế thao tác.

## 3. AI prompt là một đặc tả tác vụ, không phải câu nhắc thao tác
Phân biệt `kind=command` (lệnh terminal thật), `kind=action` (thao tác người dùng), `kind=ai_prompt` (gửi vào mô hình AI để tạo sản phẩm có thể nghiệm thu). Không đổi nhãn câu "hãy tải repository" thành AI prompt. Bài hướng dẫn công cụ có thể chỉ cần command/action; không ép thêm bộ prompt vô ích. Bài AI Prompt Guide cần ít nhất 3 prompt AI, Prompt Workflow cần ít nhất 4 prompt AI liên kết thành quy trình; ưu tiên 4–7 bước nếu phục vụ sản phẩm. Sản phẩm cuối phải cụ thể: ví dụ bộ kịch bản và storyboard video, đặc tả ứng dụng, bộ test, bộ hình ảnh nhất quán, báo cáo nghiên cứu. Không nói AI có thể thao tác phần mềm hoặc chạy lệnh nếu công cụ đó không có khả năng đã xác nhận.

Mỗi prompt AI là một đặc tả copy-paste độc lập, tối thiểu 180 đơn vị từ **phần nội dung**, hướng tới 260–450, có đúng sáu nhãn riêng trên một dòng, giữ nguyên nhãn tiếng Anh dưới đây; nội dung bằng tiếng Việt (hoặc ngôn ngữ cần thiết cho công cụ được giải thích). Không thêm các nhãn lặp, không chỉ dán mẫu rỗng. Không kéo dài cho đủ từ; viết chỉ dẫn có giá trị. Các trường:

[CONTEXT]
Vai trò, sản phẩm, người nhận, mục tiêu và tình huống cụ thể. Nêu rõ vị trí trong chuỗi.

[INPUT]
Biến có nghĩa theo dạng `[INPUT: brief_video]`, `[INPUT: approved_script]`, v.v. Nêu cấu trúc dữ liệu cần có, đầu ra bước trước cần dán vào đâu, cách xử lý thiếu dữ liệu. Trường input ngoài prompt phải có ví dụ giả định cụ thể, không chỉ nói "dữ liệu hợp lệ". Biến trong prompt phải giữ ở dạng để người đọc điền.

[TASK]
Mô tả phương pháp xử lý theo trình tự, tiêu chí ra quyết định, cách xử lý trường hợp khó hoặc chưa chắc chắn. Không chỉ nói "hãy tạo ra sản phẩm tốt". Không yêu cầu tiết lộ chuỗi suy nghĩ bí mật; yêu cầu kết quả, lý do ngắn gọn, bằng chứng và giả định kiểm chứng được.

[CONSTRAINTS]
Các ràng buộc thật sự của sản phẩm: đối tượng, thời lượng/độ dài, phong cách, tính nhất quán, nguồn/bản quyền, an toàn, điều không được bịa, phạm vi không có quyền truy cập. Nếu dữ liệu không đủ, yêu cầu ghi vấn đề/chờ xác nhận, không suy diễn.

[OUTPUT]
Định dạng đầu ra chi tiết có tên artifact, các trường hoặc mẫu cấu trúc và tiêu chuẩn hoàn thành; có thể mang sang bước tiếp. Không yêu cầu đầu ra phụ thuộc một tính năng không được tài liệu chứng minh.

[QUALITY CHECK]
Tự soát theo tiêu chí đo hoặc so sánh cụ thể, kiểm tra các mục thiếu, sai dữ kiện, mâu thuẫn và đề xuất sửa. Xác định rõ khi nào phải trả trạng thái NEEDS_REVISION thay vì tự nhận đã đạt.

Ngoài prompt, `expected_output` mô tả artifact và ít nhất một ví dụ cấu trúc, `validation` hướng dẫn người dùng thực hiện nghiệm thu (không chỉ "kiểm tra kết quả"), `handoff` nêu tên artifact và trường cần đưa vào bước kế. Không dùng cùng prompt đổi tên để tạo nhiều bước. Bước cuối phải nghiệm thu thành phẩm. Với command/action vẫn giữ lệnh thật ngắn gọn; giải thích ở đầu vào/đầu ra/nghiệm thu/chuyển tiếp; không độn lệnh. Mỗi trường cần cụ thể, không dùng cùng văn mẫu cho mọi bước. Các mẫu đề xuất phải được ghi là chưa chạy thử.

## 4. Tự kiểm tra trước khi trả bài
Đọc bài như độc giả đang làm việc: có hoàn thành được nhiệm vụ mà tiêu đề hứa không? Có thể hiểu lý do và tự khắc phục khi lỗi không? Mỗi mục có giá trị mới nào? Prompt được dán vào AI có tạo đúng artifact không? Chuỗi sau có dùng output thật của bước trước không? Có phân biệt dữ kiện đã xác minh, phân tích, giả định và minh họa? Nếu một đoạn chỉ mô tả khái quát, phát triển đoạn đó thay vì tạo thêm nhiều heading. Không viết như memo tóm tắt. Không ép độ dài khi nguồn thiếu; thu hẹp phạm vi và ghi rõ, không bịa. Không tự cho điểm cao vì có đúng heading hay đủ nhãn.
