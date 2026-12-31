# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## GitHub - deepseek-ai/deepseek-harness: DeepSeek Harness: Everything is a Plugin.

Khi tìm hiểu về các open-source agent harness mới nổi, điều mình quan tâm là cách cấu trúc lõi của framework định hình khả năng mở rộng thực tế. DeepSeek Harness (dsh) do DeepSeek AI phát triển mang đến một cách tiếp cận đáng chú ý khi áp dụng mô hình mọi thứ là plugin dựa trên Cordis. Tuy nhiên, dự án hiện đang trong giai đoạn developer preview với nhiều thay đổi có thể phá vỡ tính tương thích.

## Tổng quan về DeepSeek Harness và kiến trúc Everything-is-a-Plugin

Khi tìm hiểu về các open-source agent harness mới nổi, điều mình quan tâm là cách cấu trúc lõi của framework định hình khả năng mở rộng thực tế. DeepSeek Harness (dsh) do DeepSeek AI phát triển mang đến một cách tiếp cận đáng chú ý khi áp dụng mô hình mọi thứ là plugin dựa trên Cordis [88cc18d3d58e4bfd].

Trong kiến trúc này, mọi thành phần cấu thành sản phẩm đều đóng vai trò là plugin, từ model adapter, bộ đăng ký công cụ, nhật ký phiên cho đến chính vòng lặp agent [0b44a20daa3d1f25]. Việc thiết kế theo mô hình này giúp loại bỏ một lõi đặc quyền cố định, cho phép nhà phát triển mở rộng hệ thống bằng cách gắn một plugin mới bên cạnh các plugin sẵn có [0b44a20daa3d1f25].

Tuy nhiên, việc theo đuổi triết lý mọi thứ là plugin cũng đi kèm với các thử thách vận hành nhất định [0b44a20daa3d1f25]. Khi mọi thành phần đều có thể thay thế từ cấu hình, việc theo dõi các lớp phụ thuộc và gỡ lỗi cấu hình hệ thống đòi hỏi sự cẩn trọng cao từ phía người vận hành, đặc biệt trong bối cảnh dự án đang lặp mã rất nhanh [88cc18d3d58e4bfd].

## Cơ chế hoạt động của Profile và Bundle trong Cordis

Khi đi sâu vào cấu hình hệ thống, điều mình quan tâm là cách các lớp cấu hình được tổ chức để người vận hành dễ dàng can thiệp mà không làm hỏng toàn bộ khung công tác. Trong DeepSeek Harness, một hệ thống đang chạy thực chất là một cây plugin được tổng hợp lúc khởi động từ các lớp được sắp xếp theo thứ tự [0b44a20daa3d1f25].

Cơ chế này xoay quanh khái niệm profile và bundle. Profile là một cấu trúc được đặt tên lưu trữ trong thư mục Harness home, có nhiệm vụ liệt kê các bundle mà nó xếp chồng, chứa các plugin ngoài cây chính và duy trì tệp cordis.patch.yml của người dùng [0b44a20daa3d1f25]. Trong khi đó, bundle đóng vai trò là định dạng phân phối cho các hàng cấu hình Cordis và mã nguồn đi kèm, giúp các thành phần do nó chèn vào vẫn giữ được tính linh hoạt để các lớp phía trên tiếp tục vá [0b44a20daa3d1f25].

Đa số các profile được cung cấp sẵn sẽ xếp chồng một bundle chế độ ứng dụng đè lên dsh-base, trong khi các profile độc lập sẽ tự quản lý toàn bộ cây cấu hình tường minh của mình mà không cần dsh-base [0b44a20daa3d1f25]. Để kiểm tra cấu trúc cây thực tế mà máy tính đang khởi động, người vận hành có thể sử dụng lệnh chính thức dsh --profile web --dump-config nhằm quan sát các hàng cấu hình có thể được thay thế bằng bản vá của riêng mình [0b44a20daa3d1f25].

## Giới hạn phiên bản developer preview và cách theo dõi cập nhật

Việc sử dụng một khung công tác mã nguồn mở đang trong giai đoạn đầu đòi hỏi sự cẩn trọng trước các rủi ro thay đổi. Tài liệu dự án ghi nhận rõ ràng rằng DeepSeek Harness đang nằm ở giai đoạn developer preview và lặp mã rất nhanh, đồng thời cảnh báo sẽ xuất hiện các thay đổi phá vỡ tính tương thích [88cc18d3d58e4bfd].

Điều này đồng nghĩa với việc người phát triển cần theo dõi sát sao các thông báo từ kho lưu trữ chính thức và cân nhắc kỹ trước khi đưa các bản cập nhật mới vào môi trường thử nghiệm dài hạn. Việc nắm bắt các mốc thay đổi cấu trúc plugin hoặc cập nhật từ cộng đồng qua các kênh chính thống sẽ giúp giảm thiểu rủi ro xung đột khi các phiên bản mới ra mắt.

Để nghiệm thu và theo dõi, nhà phát triển có thể tham khảo tài liệu kiến trúc và hướng dẫn phát triển được cung cấp kèm theo mã nguồn, qua đó đảm bảo mọi tùy chỉnh cục bộ tuân thủ đúng định hướng kỹ thuật mà nhóm phát triển DeepSeek AI đặt ra [88cc18d3d58e4bfd].

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Khởi chạy Web UI cục bộ qua npx

**Đầu vào:** Môi trường đã cài đặt Node.js

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Khởi động tiến trình Web UI tại \`http://127.0.0.1:3080\`

**Kiểm tra:** Kiểm tra sự xuất hiện của tiến trình tại địa chỉ cổng 3080

**Chuyển tiếp:** Đã hoàn tất việc khởi chạy nhanh để khảo sát giao diện.

## Kết luận

Lựa chọn DeepSeek Harness trong giai đoạn developer preview đòi hỏi sự cân nhắc kỹ lưỡng giữa tính linh hoạt của kiến trúc plugin và rủi ro thay đổi cú pháp. Việc khởi chạy qua lệnh npx hoặc build từ mã nguồn giúp lập trình viên nhanh chóng khảo sát giao diện, nhưng cần theo dõi sát sao các bản cập nhật từ kho lưu trữ chính thức.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn developer preview và có thể phát sinh các thay đổi phá vỡ tương thích.
- Chưa có các đánh giá benchmark độc lập ngoài tài liệu dự án.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-31.

- [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-31.

- [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2026-12-31.
