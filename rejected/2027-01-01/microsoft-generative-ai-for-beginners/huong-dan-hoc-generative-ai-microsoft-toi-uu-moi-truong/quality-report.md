# Báo cáo chất lượng biên tập

- Trạng thái: **rejected**
- Điểm cuối: chưa chấm (kiểm tra cục bộ chưa đạt)
- Ngưỡng: 90
- Độ dài (đếm từ xấp xỉ): 2165
- Kiểm duyệt con người: chưa thực hiện. Điểm AI là chỉ báo nội bộ, không phải chứng nhận chính xác hay SEO.

## Điểm thành phần
| Tiêu chí | Điểm | Tối đa | Điểm sàn |
|---|---:|---:|---:|
| Độ chính xác | — | 20 | — |
| Chất lượng nguồn | — | 15 | — |
| Chiều sâu | — | 15 | — |
| Giá trị thực tế | — | 15 | — |
| Tính nguyên bản | — | 10 | — |
| SEO và search intent | — | 10 | — |
| Tiếng Việt | — | 10 | — |
| Định dạng | — | 5 | — |

## Kiểm tra kỹ thuật tĩnh
- Không thực thi công cụ hay câu lệnh của bài.

## Chiều sâu từng phần (không tính code, prompt, heading, danh sách)
- Diễn giải: 1991/1500 đơn vị từ
- Mục phát triển đầy đủ: 5/4

| Mục | Từ | Đoạn phát triển |
|---|---:|---:|
| 1 | 230 | 2 |
| 2 | 268 | 2 |
| 3 | 418 | 3 |
| 4 | 407 | 3 |
| 5 | 415 | 2 |

## Kiểm tra bằng mã nguồn (không phải điểm SEO)
- Phiên bản quy tắc: 3.3.4
- Số từ phần diễn giải, không gồm code/prompt: 1991
- Số từ trong bộ prompt: 30
- Số câu dài bị lặp: 0
- Đoạn văn dài gần trùng nhau: 0
- Tỷ lệ từ lặp trong các câu dài: 0.0%
- Từ khóa dự kiến: hướng dẫn học Generative AI Microsoft
- Số lần xuất hiện cụm từ chính xác: 0 (chỉ để rà soát, không phải mật độ mục tiêu)

## Lập luận biên tập aHí
- **Luận đề:** Việc tối ưu hóa quy trình học tập khóa Generative AI for Beginners bắt đầu từ việc kiểm soát dung lượng tải xuống qua sparse checkout và phân tách môi trường phát triển cho các bài thực hành chuyên biệt như Lesson 17.
- **Quyết định của độc giả:** Độc giả cần xác định nhu cầu học tập (lý thuyết 'Learn' hoặc thực hành 'Build') và khả năng tiếp cận dịch vụ (Azure OpenAI, Foundry, hoặc chạy cục bộ) để thiết lập môi trường phù hợp ngay từ đầu.
- **Phản đề:** Việc cài đặt môi trường chung tại thư mục root có thể gây lỗi phụ thuộc, đặc biệt với các bài học yêu cầu cấu hình đặc thù như Lesson 17, khiến phương pháp tiếp cận 'một cấu hình cho tất cả' trở nên không hiệu quả.
- **Đánh đổi:** Sử dụng sparse checkout tiết kiệm đáng kể thời gian và dung lượng lưu trữ do bỏ qua tài liệu dịch thuật, nhưng người học cần cẩn thận để không bỏ sót các file cấu hình quan trọng nếu thay đổi phạm vi tải xuống tùy ý.
- **Đóng góp riêng:** Đề xuất checklist nghiệm thu môi trường trước khi chạy mỗi bài thực hành: (1) Xác nhận phiên bản Python 3.12+, (2) Kiểm tra file .env hoặc cấu hình provider riêng biệt của bài đó, (3) Đối chiếu yêu cầu đặc thù của Lesson 17 nếu làm việc với Agent framework.
- **Cách kiểm chứng:** Kiểm tra bằng cách chạy lệnh git sparse-checkout thành công, xác nhận phiên bản python --version đạt 3.12 trở lên và kiểm tra sự tồn tại của file cấu hình đặc thù trong thư mục bài học (ví dụ: các biến môi trường cho Azure hoặc Foundry).

## Đối chứng trước khi viết
- Phát hiện được đánh giá: 4
- Phát hiện không đủ căn cứ: 0
- Phát hiện phải thu hẹp: 0
- Finding 0 — supported: Nguồn xác nhận rõ ràng cấu trúc 21 bài học với hai nhãn 'Learn' và 'Build'.
- Finding 1 — supported: Tài liệu chính thức cung cấp lệnh cụ thể cho Bash/macOS/Linux và CMD (Windows) để thực hiện sparse checkout.
- Finding 2 — supported: Tài liệu dự án ghi rõ khuyến nghị phiên bản Python 3.14.11 và mức tối thiểu là 3.12.
- Finding 3 — supported: Nguồn chỉ rõ bài 17 có yêu cầu độc lập so với hướng dẫn thiết lập chung của khóa học.

## Trùng lặp với hồ sơ nguồn
- Tỷ lệ từ trùng trong văn xuôi: 0.0%
- Phép đo chuỗi từ, không phát hiện toàn bộ bản dịch, diễn giải hoặc trang Internet chưa thu thập.

## Mục tiêu biên tập
- Đối tượng: Người mới bắt đầu tìm hiểu và lập trình viên muốn xây dựng ứng dụng AI với nền tảng Python hoặc TypeScript.
- Kết quả độc giả cần đạt: Độc giả nắm vững quy trình bắt đầu khóa học một cách khoa học, tiết kiệm tài nguyên máy tính và tránh các lỗi cấu hình thường gặp.
- Tình huống minh họa: Người dùng muốn tiết kiệm không gian đĩa và thời gian cài đặt bằng cách chỉ lấy nội dung khóa học cần thiết, thực hiện thiết lập môi trường Python 3.12+ và cấu hình provider theo hướng dẫn riêng của từng bài tập.
- Cách kiểm tra: Độc giả xác nhận lệnh sparse-checkout đã loại bỏ thư mục translations, kiểm tra phiên bản Python 3.12+ và chạy thử script mẫu trong folder 'Build' để đảm bảo không lỗi kết nối.

Câu hỏi phải giải đáp:
- Làm sao để chỉ tải phần nội dung cần thiết của khóa học mà không tốn dung lượng cho hàng chục ngôn ngữ?
- Sự khác biệt trong yêu cầu cài đặt giữa bài học thông thường và bài 17 là gì?

## Các vòng rà soát
| Vòng | Điểm | Lỗi chặn |
|---|---:|---:|

## Hồ sơ nguồn
- Số nguồn: 3
- Nguồn chính thức: 0
- Chính sách nguồn: project_primary_only
- Nhà xuất bản độc lập: 1

## Lỗi chặn xuất bài
- Claim excerpt not present verbatim or outside length bounds

## Cảnh báo
- Meta description outside editorial target 140–155 characters
- SEO title outside editorial target 50–65 characters

## Vấn đề thực tế
Không có mục được ghi nhận.

## Lỗi biên tập cần xử lý
Không có mục được ghi nhận.

## Nhận xét biên tập
Không có mục được ghi nhận.

## Đề xuất cải thiện
Không có mục được ghi nhận.
