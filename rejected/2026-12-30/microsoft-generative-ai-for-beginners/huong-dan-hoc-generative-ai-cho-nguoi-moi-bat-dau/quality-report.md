# Báo cáo chất lượng biên tập

- Trạng thái: **rejected**
- Điểm cuối: chưa chấm (kiểm tra cục bộ chưa đạt)
- Ngưỡng: 90
- Độ dài (đếm từ xấp xỉ): 1900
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
- Lỗi chặn: workflow\_1: Command step lacks a recognizable executable invocation

## Chiều sâu từng phần (không tính code, prompt, heading, danh sách)
- Diễn giải: 1752/1500 đơn vị từ
- Mục phát triển đầy đủ: 0/4

| Mục | Từ | Đoạn phát triển |
|---|---:|---:|
| 1 | 419 | 1 |
| 2 | 374 | 1 |
| 3 | 335 | 1 |
| 4 | 420 | 1 |
- Lỗi chặn: Too many underdeveloped sections

## Kiểm tra bằng mã nguồn (không phải điểm SEO)
- Phiên bản quy tắc: 3.2.3
- Số từ phần diễn giải, không gồm code/prompt: 1752
- Số từ trong bộ prompt: 27
- Số câu dài bị lặp: 0
- Đoạn văn dài gần trùng nhau: 0
- Tỷ lệ từ lặp trong các câu dài: 0.0%
- Từ khóa dự kiến: hướng dẫn học Generative AI cho người mới bắt đầu
- Số lần xuất hiện cụm từ chính xác: 0 (chỉ để rà soát, không phải mật độ mục tiêu)

## Lập luận biên tập aHí
- **Luận đề:** Việc tiếp cận khóa học Generative AI for Beginners yêu cầu người học tập trung vào cấu hình riêng biệt của từng bài học thay vì chỉ thiết lập môi trường toàn cục, nhằm đảm bảo các dependencies phức tạp như bài 17 hoạt động chính xác.
- **Quyết định của độc giả:** Độc giả cần chọn phương thức vận hành mô hình (Azure, OpenAI, hay Local) và chuẩn bị môi trường phát triển tuân thủ theo hướng dẫn riêng của bài học cụ thể thay vì chỉ dựa vào cấu hình gốc của repository.
- **Phản đề:** Một số người học có thể cho rằng việc cấu hình môi trường toàn cục là đủ để bắt đầu, tuy nhiên cách tiếp cận này sẽ dẫn đến lỗi thiếu phụ thuộc khi triển khai các bài thực hành nâng cao như bài 17 về AI Agent.
- **Đánh đổi:** Sử dụng sparse checkout giúp tiết kiệm dung lượng đáng kể khi loại bỏ các bản dịch không cần thiết, nhưng đòi hỏi người học phải thực hiện chính xác các lệnh Git thay vì clone mặc định, đồng thời việc chọn chạy mô hình Local giúp miễn phí bản quyền nhưng yêu cầu cấu hình phần cứng cục bộ.
- **Đóng góp riêng:** Bài viết đề xuất quy trình nghiệm thu 3 bước: (1) Clone tối ưu bằng sparse checkout, (2) Kiểm tra yêu cầu môi trường local cho bài học cụ thể (đặc biệt là bài 17), và (3) Đối chiếu sự khác biệt về dependencies giữa bài học tổng quát và các dự án agent thực tế.
- **Cách kiểm chứng:** Kiểm tra bằng cách chạy mã nguồn mẫu trong thư mục bài học tương ứng. Tiêu chí thành công là mã nguồn thực thi mà không có thông báo lỗi về phiên bản Python (yêu cầu tối thiểu 3.12) hoặc thiếu thư viện. Nếu gặp lỗi, người học cần truy cập vào file README cục bộ của bài đó để rà soát biến môi trường thay vì sửa cấu hình root.

## Đối chứng trước khi viết
- Phát hiện được đánh giá: 4
- Phát hiện không đủ căn cứ: 0
- Phát hiện phải thu hẹp: 0
- Finding 0 — supported: Dữ liệu nguồn xác nhận rõ ràng cấu trúc 21 bài học với nhãn 'Learn' và 'Build' cùng sự hỗ trợ ngôn ngữ lập trình tương ứng.
- Finding 1 — supported: Tài liệu dự án cung cấp lệnh git cụ thể để bỏ qua các thư mục translations, giúp tiết kiệm dung lượng đáng kể.
- Finding 2 — supported: Thông tin về phiên bản Python được nêu rõ trong tài liệu hướng dẫn cài đặt của dự án.
- Finding 3 — supported: Nguồn liệt kê đầy đủ các tùy chọn kết nối mô hình này cho người học.

## Trùng lặp với hồ sơ nguồn
- Tỷ lệ từ trùng trong văn xuôi: 0.9%
- Phép đo chuỗi từ, không phát hiện toàn bộ bản dịch, diễn giải hoặc trang Internet chưa thu thập.

## Mục tiêu biên tập
- Đối tượng: Người mới bắt đầu tìm hiểu về ứng dụng AI (Generative AI) có kiến thức lập trình cơ bản bằng Python hoặc TypeScript.
- Kết quả độc giả cần đạt: Độc giả hiểu rõ cách bắt đầu học từ repository Microsoft, tránh các lỗi môi trường phổ biến và biết cách lựa chọn hạ tầng triển khai mô hình phù hợp với điều kiện cá nhân.
- Tình huống minh họa: Người dùng cấu hình môi trường để chạy bài 17, yêu cầu tuân thủ cấu hình riêng của bài học bao gồm Microsoft Foundry và Entra ID, thay vì dựa vào môi trường toàn cục.
- Cách kiểm tra: Xác nhận môi trường thành công thông qua việc thực thi code của từng bài học và rà soát file README cục bộ nếu có lỗi dependency.

Câu hỏi phải giải đáp:
- Sự khác biệt về môi trường giữa bài học chung và các bài tập thực hành phức tạp (ví dụ bài 17) là gì?
- Làm sao để clone repository này mà không tải toàn bộ dữ liệu dịch thuật khổng lồ?

## Các vòng rà soát
| Vòng | Điểm | Lỗi chặn |
|---|---:|---:|

## Hồ sơ nguồn
- Số nguồn: 3
- Nguồn chính thức: 0
- Chính sách nguồn: project_primary_only
- Nhà xuất bản độc lập: 1

## Lỗi chặn xuất bài
- Invalid prompt formatting or unsafe URL
- Too many underdeveloped sections
- workflow\_1: Command step lacks a recognizable executable invocation

## Cảnh báo
- Meta description outside editorial target 140–155 characters

## Vấn đề thực tế
Không có mục được ghi nhận.

## Lỗi biên tập cần xử lý
Không có mục được ghi nhận.

## Nhận xét biên tập
Không có mục được ghi nhận.

## Đề xuất cải thiện
Không có mục được ghi nhận.
