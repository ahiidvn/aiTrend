# Báo cáo chất lượng biên tập

- Trạng thái: **rejected**
- Điểm cuối: chưa chấm (kiểm tra cục bộ chưa đạt)
- Ngưỡng: 90
- Độ dài (đếm từ xấp xỉ): 1703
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
- Diễn giải: 1562/1500 đơn vị từ
- Mục phát triển đầy đủ: 4/4

| Mục | Từ | Đoạn phát triển |
|---|---:|---:|
| 1 | 228 | 2 |
| 2 | 327 | 2 |
| 3 | 349 | 3 |
| 4 | 387 | 3 |
- Prompt 2: 19 từ; trường thiếu/yếu: không

## Kiểm tra bằng mã nguồn (không phải điểm SEO)
- Phiên bản quy tắc: 3.2.5
- Số từ phần diễn giải, không gồm code/prompt: 1562
- Số từ trong bộ prompt: 34
- Số câu dài bị lặp: 0
- Đoạn văn dài gần trùng nhau: 0
- Tỷ lệ từ lặp trong các câu dài: 0.0%
- Từ khóa dự kiến: học lập trình generative ai
- Số lần xuất hiện cụm từ chính xác: 0 (chỉ để rà soát, không phải mật độ mục tiêu)

## Lập luận biên tập aHí
- **Luận đề:** Việc thiết lập môi trường cho khóa học Generative AI của Microsoft đòi hỏi sự phân tách cấu hình giữa quy trình chung và các yêu cầu đặc thù của từng bài học, đặc biệt là việc lựa chọn phương thức thực thi mô hình phù hợp với tài nguyên cá nhân.
- **Quyết định của độc giả:** Độc giả cần quyết định giữa việc sử dụng Cloud API (Azure/OpenAI) để tối ưu hóa hiệu năng hoặc chạy Foundry Local nếu muốn làm việc ngoại tuyến hoàn toàn, đồng thời phải thực hiện sparse checkout để tránh tải dữ liệu không cần thiết.
- **Phản đề:** Việc phụ thuộc vào các cấu hình cài đặt cục bộ phức tạp như ở bài 17 có thể gây xung đột với môi trường phát triển chung, làm tăng rào cản kỹ thuật thay vì giúp người học tập trung vào khái niệm AI.
- **Đánh đổi:** Sử dụng Foundry Local giúp loại bỏ chi phí cloud nhưng yêu cầu tài nguyên phần cứng tại chỗ; trong khi đó, Cloud API giảm tải phần cứng nhưng đòi hỏi quản lý thông tin xác thực và chi phí dịch vụ.
- **Đóng góp riêng:** Đề xuất quy trình 'Cấu hình phân tầng': thiết lập môi trường gốc bằng Python 3.14.11 qua sparse checkout, sau đó cô lập các phụ thuộc của bài 17 trong virtual environment riêng biệt để đảm bảo tính ổn định cho toàn bộ lộ trình học.
- **Cách kiểm chứng:** Xác thực bằng cách chạy thành công các script mẫu trong từng bài học (đặc biệt là bài 17). Thất bại được xác định khi phát sinh lỗi dependency hoặc thiếu hụt quyền truy cập (Microsoft Entra ID) trong môi trường đã thiết lập.

## Đối chứng trước khi viết
- Phát hiện được đánh giá: 3
- Phát hiện không đủ căn cứ: 0
- Phát hiện phải thu hẹp: 1
- Finding 0 — supported: Thông tin về số lượng bài học và cách phân loại (Learn/Build) được xác nhận trực tiếp trong README của dự án.
- Finding 1 — supported: Tài liệu dự án liệt kê rõ bốn tùy chọn này, bao gồm khả năng vận hành ngoại tuyến với Foundry Local.
- Finding 2 — qualified: Tài liệu chỉ rõ cấu hình của bài 17 cần được thực hiện riêng biệt thay vì áp dụng chung cho root setup.

## Trùng lặp với hồ sơ nguồn
- Tỷ lệ từ trùng trong văn xuôi: 8.0%
- Phép đo chuỗi từ, không phát hiện toàn bộ bản dịch, diễn giải hoặc trang Internet chưa thu thập.

## Mục tiêu biên tập
- Đối tượng: Các lập trình viên và người học muốn bắt đầu xây dựng ứng dụng Generative AI nhưng chưa rõ quy trình thiết lập môi trường và lựa chọn công cụ triển khai mô hình.
- Kết quả độc giả cần đạt: Độc giả sở hữu một môi trường học tập sẵn sàng, hiểu cách chọn công cụ thực thi và nắm rõ lộ trình thực hành phù hợp với tài nguyên cá nhân.
- Tình huống minh họa: Độc giả tập trung vào thiết lập môi trường phát triển (Python 3.14.11) và xử lý phụ thuộc riêng cho bài 17.
- Cách kiểm tra: Độc giả thực hiện xác thực thông qua việc chạy script mẫu trong bài học, coi các lỗi dependency là tiêu chí thất bại cần xử lý.

Câu hỏi phải giải đáp:
- Tôi nên chọn môi trường nào để thực hành: Cloud API hay chạy mô hình cục bộ?
- Làm sao để clone repository nhanh chóng mà không cần tải hàng chục thư mục dịch thuật không cần thiết?

## Các vòng rà soát
| Vòng | Điểm | Lỗi chặn |
|---|---:|---:|

## Hồ sơ nguồn
- Số nguồn: 3
- Nguồn chính thức: 0
- Chính sách nguồn: project_primary_only
- Nhà xuất bản độc lập: 1

## Lỗi chặn xuất bài
- Long verbatim source overlap

## Cảnh báo
- Planned keyword not present verbatim in title or opening; verify intent and natural synonyms, do not force repetition
- SEO title outside editorial target 50–65 characters

## Vấn đề thực tế
Không có mục được ghi nhận.

## Lỗi biên tập cần xử lý
Không có mục được ghi nhận.

## Nhận xét biên tập
Không có mục được ghi nhận.

## Đề xuất cải thiện
Không có mục được ghi nhận.
