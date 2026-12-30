# Báo cáo chất lượng biên tập

- Trạng thái: **rejected**
- Điểm cuối: chưa chấm (kiểm tra cục bộ chưa đạt)
- Ngưỡng: 90
- Độ dài (đếm từ xấp xỉ): 1559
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
- Diễn giải: 1471/1500 đơn vị từ
- Mục phát triển đầy đủ: 4/4

| Mục | Từ | Đoạn phát triển |
|---|---:|---:|
| 1 | 342 | 3 |
| 2 | 304 | 2 |
| 3 | 309 | 3 |
| 4 | 291 | 3 |
- Lỗi chặn: Deep editorial prose insufficient

## Kiểm tra bằng mã nguồn (không phải điểm SEO)
- Phiên bản quy tắc: 3.2.7
- Số từ phần diễn giải, không gồm code/prompt: 1471
- Số từ trong bộ prompt: 28
- Số câu dài bị lặp: 0
- Đoạn văn dài gần trùng nhau: 0
- Tỷ lệ từ lặp trong các câu dài: 0.0%
- Từ khóa dự kiến: hướng dẫn học Generative AI Microsoft
- Số lần xuất hiện cụm từ chính xác: 0 (chỉ để rà soát, không phải mật độ mục tiêu)

## Lập luận biên tập aHí
- **Luận đề:** Repository 'Generative AI for Beginners' của Microsoft là một lộ trình học thuật mở, đòi hỏi độc giả phải chủ động cấu hình môi trường dựa trên yêu cầu cụ thể của từng bài học (lesson-specific) thay vì chỉ thiết lập cấu hình chung.
- **Quyết định của độc giả:** Độc giả cần xác định mục tiêu học tập (Learn hoặc Build) và khả năng tài chính/tài khoản (Azure/Foundry/Local) trước khi bắt đầu để chọn môi trường chạy code phù hợp nhất với điều kiện cá nhân.
- **Phản đề:** Việc repository hỗ trợ đa dạng tùy chọn từ Cloud (Azure, OpenAI) đến Local có thể gây rối cho người mới bắt đầu, đặc biệt khi các bài học nâng cao như bài 17 yêu cầu sự phụ thuộc phức tạp vào .NET hoặc Entra ID.
- **Đánh đổi:** Sử dụng sparse checkout giúp tiết kiệm thời gian và tài nguyên tải xuống đáng kể bằng cách lược bỏ hơn 50 ngôn ngữ dịch, nhưng người học sẽ mất khả năng tham khảo các phiên bản README bằng ngôn ngữ mẹ đẻ nếu cần đối chiếu thuật ngữ.
- **Đóng góp riêng:** Đề xuất quy trình nghiệm thu môi trường 3 bước: 1. Kiểm tra version Python (3.12+), 2. Thực hiện sparse checkout, 3. Đánh giá tính sẵn sàng của model provider (Azure vs Local) trước khi bắt đầu mỗi bài học build, giúp tránh lỗi module phụ thuộc ngay từ giai đoạn khởi tạo.
- **Cách kiểm chứng:** Xác minh môi trường bằng cách chạy thành công script 'Hello World' trong bài Setup đầu tiên; đối với các bài học build, nếu gặp lỗi module, hãy ưu tiên kiểm tra file README riêng biệt của bài học đó thay vì cấu hình môi trường tổng quát.

## Đối chứng trước khi viết
- Phát hiện được đánh giá: 3
- Phát hiện không đủ căn cứ: 0
- Phát hiện phải thu hẹp: 1
- Finding 0 — supported: Nguồn xác nhận rõ ràng cấu trúc 21 bài học và tính độc lập của từng nội dung.
- Finding 1 — supported: Tài liệu cung cấp lệnh cụ thể cho Bash và CMD để thực hiện sparse checkout cho mục đích này.
- Finding 2 — qualified: Tài liệu chính thức nêu rõ phiên bản Python nhưng đồng thời cảnh báo về các phụ thuộc riêng tại bài 17.

## Trùng lặp với hồ sơ nguồn
- Tỷ lệ từ trùng trong văn xuôi: 1.0%
- Phép đo chuỗi từ, không phát hiện toàn bộ bản dịch, diễn giải hoặc trang Internet chưa thu thập.

## Mục tiêu biên tập
- Đối tượng: Lập trình viên và người mới bắt đầu muốn tìm hiểu quy trình xây dựng ứng dụng AI từ cơ bản đến nâng cao.
- Kết quả độc giả cần đạt: Độc giả nắm vững quy trình bắt đầu học AI từ repository của Microsoft, tự tin thiết lập môi trường và biết cách tùy chỉnh lộ trình học theo khả năng.
- Tình huống minh họa: Người dùng không có tài khoản Azure OpenAI có thể lựa chọn chạy model cục bộ (Foundry Local) hoặc sử dụng .NET 8 SDK trở lên đối với các bài học yêu cầu agent.
- Cách kiểm tra: Kiểm tra sự thành công bằng cách chạy được đoạn code ví dụ trong bài học đầu tiên sau khi đã thiết lập môi trường. Nếu gặp lỗi thiếu module, kiểm tra lại file README riêng của bài học đó.

Câu hỏi phải giải đáp:
- Tại sao cần sử dụng sparse checkout thay vì clone toàn bộ repository?
- Làm sao để biết mình cần chọn tùy chọn Azure OpenAI hay Foundry cho bài học thực hành?

## Các vòng rà soát
| Vòng | Điểm | Lỗi chặn |
|---|---:|---:|

## Hồ sơ nguồn
- Số nguồn: 3
- Nguồn chính thức: 0
- Chính sách nguồn: project_primary_only
- Nhà xuất bản độc lập: 1

## Lỗi chặn xuất bài
- Deep editorial prose insufficient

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
