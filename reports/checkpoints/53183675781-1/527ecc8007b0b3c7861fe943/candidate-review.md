# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Khám Phá DeepSeek Harness: Kiến Trúc Mọi Thứ Là Plugin Và Quy Trình Khởi Chạy Thực Tế

Khi tìm hiểu các hệ thống agent mã nguồn mở gần đây, điều mình quan tâm là cách các kỹ sư cấu trúc lõi ứng dụng để việc mở rộng không làm phức tạp hóa mã nguồn gốc. DeepSeek Harness (dsh) do DeepSeek AI phát triển tiếp cận bài toán này bằng triết lý mọi thứ đều là plugin. Hệ thống không có một nhân độc quyền cố định nào mà vận hành dựa trên khung Cordis, cho phép thay thế từ adapter mô hình, kho chứa công cụ, nhật ký phiên cho đến vòng lặp agent hoàn toàn thông qua cấu hình. Để đảm bảo tính minh bạch và kiểm soát, dự án cung cấp các tài liệu hướng dẫn an toàn và kiến trúc chi tiết, người dùng cần đọc kỹ trước khi thiết lập để hiểu rõ phạm vi xử lý dữ liệu và quyền truy cập của các plugin trong môi trường cục bộ.

## Kiến trúc 'Mọi thứ là plugin' và nền tảng Cordis

Khi tìm hiểu cách DeepSeek Harness vận hành, điều mình quan tâm là cách dự án giải quyết bài toán mở rộng mà không làm phình to mã nguồn cốt lõi. Theo tài liệu chính thức, DeepSeek Harness (dsh) là một mã nguồn mở agent harness phát triển bởi DeepSeek AI với kiến trúc mọi thứ là plugin. Hệ thống được cung cấp năng lượng bởi Cordis, trong đó mọi thành phần đều là plugin bao gồm model adapter, tool registry, session log và agent loop. Nhờ mô hình này, mỗi thành phần đều có thể thay thế hoàn toàn từ cấu hình mà không cần can thiệp vào mã nguồn gốc.

Sự khác biệt cốt lõi của mô hình này nằm ở việc không có một nhân độc quyền cố định nào phải vá víu trực tiếp. Thay vào đó, người phát triển mở rộng hệ thống bằng cách gắn thêm một plugin bên cạnh các plugin khác, và các đăng ký này là các hiệu ứng có thể tự hủy khi plugin đó được gỡ xuống. Cơ chế này giúp tách bạch rõ ràng giữa logic điều khiển chung và các tiện ích mở rộng, tạo sự linh hoạt tối đa trong quá trình xây dựng các ứng dụng agent phức tạp.

## Cấu trúc profile, bundle và lớp cấu hình hệ thống

Để quản lý cấu hình trong một hệ thống phân mảnh thành nhiều plugin, DeepSeek Harness sử dụng các lớp cấu hình xếp chồng lên nhau khi khởi động. Một phiên bản dsh đang chạy thực chất là một cây plugin được tổ hợp từ các lớp có thứ tự rõ ràng từ dưới lên trên.

Cấu trúc này dựa trên khái niệm profile và bundle, trong đó mỗi profile là một tập hợp có tên được lưu trong thư mục cấu hình chung, liệt kê các bundle mà nó xếp chồng và chứa tệp bản vá riêng của người dùng. Trong khi đó, bundle đóng vai trò là định dạng phân phối cho các hàng cấu hình Cordis và mã nguồn đi kèm, giúp mọi thành phần chèn vào đều giữ được tính có thể vá bởi các lớp nằm phía trên nó.

Việc quản lý các lớp cấu hình xếp chồng đòi hỏi hiểu rõ cách các bundle và profile tương tác để tránh ghi đè nhầm lẫn. Mỗi profile là một tập hợp có tên được lưu trong thư mục cấu hình chung, liệt kê các bundle mà nó xếp chồng và chứa tệp bản vá riêng của người dùng. Khi hệ thống khởi động, các lớp sẽ áp dụng theo một thứ tự cố định từ dưới lên trên, cho phép cấu hình phía trên có khả năng vá lỗi hoặc điều chỉnh hành vi của các lớp bên dưới mà không làm thay đổi mã nguồn gốc của plugin. Kỹ sư có thể kiểm tra xem cấu trúc cây plugin đã được tổ hợp chính xác hay chưa bằng cách rà soát tệp cấu hình sinh ra từ lệnh kết xuất hệ thống. Nếu xảy ra trường hợp xung đột giữa các bundle, việc kiểm tra thứ tự xếp chồng trong tệp package.json của từng gói sẽ giúp xác định chính xác thành phần nào đang chiếm quyền ưu tiên.

## Quy trình xây dựng và chạy ứng dụng từ mã nguồn

Bên cạnh phương thức chạy nhanh qua npm, việc làm việc trực tiếp từ mã nguồn là lựa chọn cần thiết khi kỹ sư muốn theo dõi hoặc tùy chỉnh các thành phần bên trong dự án. Quá trình này đòi hỏi một vài bước chuẩn bị cơ bản để tải mã, cài đặt các gói phụ thuộc và tạo ra các tệp dựng sẵn trước khi vận hành ứng dụng. Việc sử dụng pnpm trong dự án này không chỉ đơn thuần là trình quản lý gói, mà là một phần thiết yếu để duy trì tính nhất quán cho các plugin được tổ hợp thông qua Cordis. Mỗi bundle khi được build sẽ tạo ra các hàng cấu hình (config rows) cho phép hệ thống nạp các lớp plugin theo thứ tự xác định, tránh việc can thiệp trực tiếp vào mã lõi vốn không tồn tại cơ chế đặc quyền.

Quy trình làm việc từ source code bắt đầu bằng việc nhân bản kho lưu trữ chính thức từ GitHub, di chuyển vào thư mục dự án, cài đặt gói và tiến hành build thông qua trình quản lý pnpm.

```bash
git clone https://github.com/deepseek-ai/deepseek-harness.git
cd deepseek-harness
pnpm install
pnpm run build
pnpm dsh web
```

Theo hướng dẫn của dự án, câu lệnh pnpm run build có vai trò chuẩn bị các tệp định hình cho kho lưu trữ. Sau đó, lệnh pnpm dsh web sẽ sử dụng trực tiếp các tệp đã được build sẵn này mà không thực hiện lại quá trình biên dịch từ đầu, giúp tiết kiệm thời gian chờ đợi trong các lần kiểm thử tiếp theo. Việc sử dụng artifact đã build sẵn giúp bảo toàn cấu trúc cây plugin mà không làm gián đoạn các lớp cấu hình đã được xếp chồng. Để kiểm chứng tính toàn vẹn của môi trường sau khi xây dựng từ source, kỹ sư có thể theo dõi phản hồi kết nối tại cổng mặc định 127.0.0.1:3080 trên máy trạm nhằm đảm bảo các tệp tĩnh đã được phục vụ chính xác bởi tiến trình máy chủ cục bộ.

## Kiểm tra cấu hình hệ thống với lệnh kết xuất profile

Sau khi thiết lập và khởi chạy môi trường, một trong những nhu cầu kỹ thuật quan trọng là xác thực cấu trúc cấu hình thực tế mà ứng dụng đang tải lên tại thời điểm khởi động. Theo kiến trúc của dự án, hệ thống dsh được tổ hợp từ các lớp plugin xếp chồng lên nhau tại thời điểm khởi động, do đó việc nắm bắt chính xác các thành phần đang hoạt động là bước kiểm chứng quan trọng.

Để quan sát cây cấu hình mà hệ thống đang thực thi ở chế độ web, người phát triển sử dụng câu lệnh kết xuất chuyên dụng sau:

```bash
dsh --profile web --dump-config
```

Lệnh này cho phép trích xuất toàn bộ các hàng cấu hình đang hoạt động mà không cần khởi động toàn bộ vòng lặp giao diện tương tác. Việc kết xuất cấu hình giúp người phát triển rà soát các thành phần plugin được nạp, kiểm tra thứ tự xếp chồng của các lớp bundle hoặc phát hiện sớm các thiết lập bị đè lấp trước khi chuyển sang các giai đoạn kiểm thử sâu hơn. Đây là công cụ hữu hiệu để đối chiếu cấu trúc cây plugin thực tế với kỳ vọng thiết lập ban đầu trước khi vận hành các tác vụ phát triển.

## Rủi ro tương thích và giới hạn trong giai đoạn Developer Preview

Bên cạnh các lợi thế về tính linh hoạt và khả năng tùy biến sâu từ kiến trúc plugin, người sử dụng cần lưu ý đến giai đoạn phát triển hiện tại của dự án trước khi đưa vào các môi trường thử nghiệm khắt khe. Theo thông tin từ kho lưu trữ mã nguồn, DeepSeek Harness hiện đang nằm trong giai đoạn developer preview và được duy trì với tốc độ lặp rất nhanh.

Chính tốc độ phát triển và mở rộng này đi kèm với thực tế là sẽ xuất hiện các thay đổi phá vỡ tính tương thích phiên bản. Do đó, các kỹ sư và nhà phát triển khi tích hợp hoặc thử nghiệm cần theo dõi sát sao nhật ký thay đổi và các bản cập nhật từ mã nguồn chính thức để tránh việc xung đột cấu hình hoặc gián đoạn luồng vận hành do các bản cập nhật không tương thích ngược.

Trong bối cảnh hệ thống chưa đạt đến mức độ ổn định dài hạn của môi trường production, phương án hợp lý là chỉ sử dụng mã nguồn cho các bài toán đánh giá tính năng cục bộ, nghiên cứu cấu trúc plugin hoặc kiểm thử giao diện Web UI trên máy trạm cá nhân thay vì triển khai trực tiếp cho các hệ thống trực tuyến quan trọng.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Khởi chạy Web UI trực tiếp qua npm

**Đầu vào:** Node.js đã được cài đặt trên hệ thống

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Tiến trình khởi động máy chủ Web UI mặc định tại địa chỉ \`http://127.0.0.1:3080\` và tự động mở trình duyệt cục bộ.

**Kiểm tra:** Kiểm tra phản hồi HTTP từ cổng 127.0.0.1:3080.

**Chuyển tiếp:** Chuyển sang giao diện Web để kiểm tra tương tác agent.

### Bước 2: Xây dựng và chạy ứng dụng từ mã nguồn kho lưu trữ

**Đầu vào:** Git và pnpm đã sẵn sàng trên máy phát triển

**Lệnh thực thi:**

```bash
git clone https://github.com/deepseek-ai/deepseek-harness.git && cd deepseek-harness && pnpm install && pnpm run build && pnpm dsh web
```

**Đầu ra mong đợi:** Kho lưu trữ được tải về, các gói phụ thuộc được cài đặt, mã nguồn được build thành công và dịch vụ Web UI chạy dựa trên các artifact đã build.

**Kiểm tra:** Xác nhận quá trình build hoàn tất không lỗi và lệnh pnpm dsh web phục vụ thành công tài nguyên.

**Chuyển tiếp:** Tiến hành tùy chỉnh cấu hình profile nếu cần.

### Bước 3: Kiểm tra cây cấu hình profile web

**Đầu vào:** Môi trường dsh đã được thiết lập hoặc cài đặt

**Lệnh thực thi:**

```bash
dsh --profile web --dump-config
```

**Đầu ra mong đợi:** Kết xuất toàn bộ các hàng cấu hình Cordis và cấu trúc cây plugin đang được áp dụng cho profile web.

**Kiểm tra:** Đọc dữ liệu kết xuất để đối chiếu các lớp bundle và plugin đang kích hoạt.

**Chuyển tiếp:** Hoàn tất kiểm tra cấu trúc hệ thống trước khi vận hành.

## Kết luận

Việc lựa chọn DeepSeek Harness mang lại sự linh hoạt tuyệt đối nhờ mô hình plugin dựa trên Cordis, cho phép thay thế từng bộ phận cốt lõi chỉ bằng tệp cấu hình. Tuy nhiên, vì dự án đang trong giai đoạn developer preview với nhịp lặp nhanh, kỹ sư cần chuẩn bị tinh thần đối mặt với các thay đổi phá vỡ tương thích và kiểm tra kỹ cây cấu hình trước khi tích hợp vào các tác vụ phát triển.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn developer preview, do đó có thể xuất hiện các thay đổi phá vỡ tính tương thích bất cứ lúc nào.
- Chưa có đánh giá hiệu năng độc lập hoặc cam kết ổn định cho môi trường vận hành chính thức production từ tài liệu chính thức.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2027-01-01.

- 2. [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2027-01-01.

- 3. [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2027-01-01.
