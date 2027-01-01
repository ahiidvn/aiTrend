# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## DeepSeek Harness: Khám phá kiến trúc Mọi thứ là Plugin và cách khởi chạy thực tế

Khi các công cụ lập trình tự động và agent harness phát triển, việc tìm kiếm một kiến trúc mở, dễ tuỳ biến thay vì đóng gói nguyên khối trở thành mối quan tâm lớn của nhiều nhà phát triển. DeepSeek Harness (dsh) xuất hiện như một mã nguồn mở agent harness phát triển bởi DeepSeek AI, xây dựng trên triết lý mọi thứ đều là plugin và được điều khiển bởi Cordis. Điều mình quan tâm là cách cấu trúc này vận hành thực tế và những rủi ro nào cần tính đến khi tiếp cận một dự án đang lặp nhanh.

## Kiến trúc mọi thứ là Plugin và nền tảng Cordis

DeepSeek Harness (dsh) được phát triển bởi DeepSeek AI dưới dạng một mã nguồn mở agent harness, định hình lại cách các thành phần cốt lõi kết nối với nhau thông qua triết lý mọi thứ là plugin và được điều khiển bởi Cordis. Trong các kiến trúc agent nguyên khối truyền thống, việc mở rộng hoặc thay thế một bộ phận như bộ lọc tin nhắn, cơ chế lưu trữ phiên làm việc hay bộ điều hợp mô hình thường đòi hỏi phải can thiệp trực tiếp vào mã nguồn trung tâm. Ngược lại, nền tảng Cordis cho phép các plugin đóng góp dịch vụ, sự kiện có kiểu dữ liệu rõ ràng và các hiệu ứng có thể đảo ngược vào một ngữ cảnh chung mà không cần đến một lõi đặc quyền nào cần vá.

Mỗi thành phần cấu thành sản phẩm từ bộ điều hợp mô hình, kho công cụ, nhật ký phiên cho đến vòng lặp agent đều đóng vai trò là một plugin độc lập có thể thay thế hoàn toàn thông qua cấu hình. Mô hình này giúp nhà phát triển mở rộng tính năng đơn giản bằng cách gắn thêm một plugin bên cạnh các thành phần sẵn có, trong đó các đăng ký dịch vụ đều là các hiệu ứng tự động thu hồi khi plugin đó gỡ tải. Việc tổ chức các lớp cấu hình theo thứ tự cố định tại thời điểm khởi động giúp hệ thống quản lý các gói phân phối một cách mạch lạc, đảm bảo mọi thay đổi cấu hình đều nằm dưới sự kiểm soát rõ ràng.

## Khởi chạy nhanh Web UI thông qua npx

Đối với các nhà phát triển muốn thử nghiệm nhanh giao diện của mã nguồn mở DeepSeek Harness mà không cần thực hiện toàn bộ các bước tải kho lưu trữ và biên dịch thủ công, tài liệu chính thức cung cấp phương thức khởi chạy trực tiếp thông qua công cụ npx của Node.js.

Lệnh khởi chạy này tự động thiết lập và mở giao diện Web UI tại địa chỉ cục định tuyến mặc định trên máy chủ nội bộ. Khi thực hiện lệnh này trong môi trường terminal, hệ thống sẽ kích hoạt tiến trình phục vụ trang web và tự động mở trình duyệt tương ứng để người dùng quan sát trực tiếp các thành phần giao diện agent harness mà không cần cấu hình phức tạp ban đầu.

```bash
npx @deepseek-ai/dsh web
```

Trong các trường hợp vận hành từ xa qua cổng kết nối SSH, tiến trình sẽ chỉ in ra URL của máy chủ thay vì cố gắng mở một trình duyệt không tồn tại trên môi trường dòng lệnh thuần túy, do các phiên làm việc từ xa bị giới hạn bởi quyền sở hữu địa chỉ chuyển tiếp cục bộ của trình khách SSH hoặc trình soạn thảo. Nếu muốn vô hiệu hóa hành vi tự động mở trình duyệt trên máy trạm cá nhân, lập trình viên có thể bổ sung tham số tương ứng vào câu lệnh để máy chủ chỉ chạy ngầm dịch vụ mạng.

## Build và chạy từ mã nguồn gốc trên máy cục bộ

Đối với các nhà phát triển muốn can thiệp sâu hơn vào mã nguồn hoặc thiết lập môi trường phát triển đầy đủ trên máy cục bộ, việc clone kho lưu trữ từ GitHub và sử dụng pnpm là phương án cần thiết. Quá trình này đòi hỏi mã nguồn được tải về hoàn toàn trước khi tiến hành cài đặt các gói phụ thuộc.

Đầu tiên, bạn cần thực hiện lệnh clone kho lưu trữ chính thức và di chuyển vào thư mục dự án vừa tạo trên máy. Sau đó, công cụ quản lý gói pnpm sẽ đảm nhận việc cài đặt toàn bộ các thư viện cần thiết theo cấu hình đã được định sẵn trong dự án.

```bash
git clone https://github.com/deepseek-ai/deepseek-harness.git
cd deepseek-harness
pnpm install
pnpm run build
pnpm dsh web
```

Trong chuỗi thao tác trên, lệnh pnpm run build đóng vai trò chuẩn bị các sản phẩm biên dịch cho kho lưu trữ. Tiếp theo, lệnh pnpm dsh web sẽ trực tiếp sử dụng các sản phẩm đã được build sẵn này để vận hành mà không cần phải thực hiện lại quá trình biên dịch từ đầu.

Việc nắm vững quy trình build thủ công từ mã nguồn gốc mang lại sự chủ động lớn hơn cho các nhà phát triển muốn can thiệp vào các gói phụ thuộc hoặc kiểm tra chi tiết các thành phần bên trong dự án. Để bắt đầu, bạn cần bảo đảm môi trường cục bộ đã cài đặt sẵn công cụ quản lý gói pnpm cùng với phiên bản Node.js tương thích theo yêu cầu của dự án. Khi thực hiện lệnh git clone và pnpm install, toàn bộ cấu trúc mã nguồn sẽ được tải xuống và các thư viện cần thiết sẽ được thiết lập chính xác vào thư mục cục bộ.

Sau khi quá trình cài đặt hoàn tất, lệnh pnpm run build sẽ đóng vai trò chuẩn bị các sản phẩm biên dịch cho kho lưu trữ. Tiếp theo, lệnh pnpm dsh web sẽ trực tiếp sử dụng các sản phẩm đã được build sẵn này để vận hành mà không cần phải thực hiện lại quá trình biên dịch từ đầu, giúp tiết kiệm đáng kể thời gian trong các chu kỳ thử nghiệm lặp đi lặp lại. Tuy nhiên, lập trình viên cần lưu ý rằng trong giai đoạn developer preview, các thay đổi cục bộ chưa được kiểm chứng kỹ lưỡng có thể dẫn đến lỗi tương thích khi framework cập nhật các phiên bản bundle mới từ kho lưu trữ chính thức.

## Xác minh cấu hình khởi động qua lệnh dump-config

Trước khi tích hợp sâu dsh vào môi trường làm việc thực tế hoặc thay đổi các thiết lập mặc định, việc nắm bắt cấu trúc phân cấp của các layer plugin là bước kiểm tra quan trọng. Một ứng dụng dsh khi chạy thực tế là một cây plugin được tổng hợp lúc khởi động từ các layer theo thứ tự cố định, trong đó mỗi bundle đóng vai trò là một định dạng phân phối cho các cấu hình Cordis và mã nguồn mà chúng gắn vào.

Để xác minh cây cấu hình mà máy của bạn thực sự nạp khi khởi động, tài liệu chính thức cung cấp một câu lệnh chuyên dụng cho phép kết xuất toàn bộ cấu hình hiện hành. Dữ liệu này giúp lập trình viên quan sát rõ các layer thành phần đang tham gia vào phiên làm việc trước khi tiến hành các bước điều chỉnh tiếp theo.

```bash
dsh --profile web --dump-config
```

Thông qua kết quả kết xuất từ lệnh trên, bất kỳ hàng cấu hình nào được in ra cũng có thể được thay thế hoặc tùy chỉnh thông qua cơ chế patch tệp YAML riêng của người dùng như `cordis.patch.yml`. Điều này tạo sự minh họa rõ ràng về cách các thành phần tương tác trong môi trường cục bộ trước khi đưa vào các bước vận hành tiếp theo.

## Rủi ro tương thích và giới hạn trong giai đoạn Developer Preview

Khi tiếp cận các công cụ mã nguồn mở trong giai đoạn đầu, việc đánh giá đúng mức độ ổn định và các rủi ro vận hành là điều cần thiết trước khi đưa vào bất kỳ quy trình thử nghiệm nào. Tài liệu từ nhà phát triển đã ghi nhận rõ ràng rằng dự án hiện đang nằm trong giai đoạn phát triển ban đầu và tiến hành lặp rất nhanh. Sự thay đổi liên tục này đồng nghĩa với việc các nhà phát triển có thể phải đối mặt với những thay đổi phá vỡ tính tương thích bất cứ lúc nào trong quá trình cập nhật mã nguồn hoặc cấu hình plugin.

Đặc biệt, vì DeepSeek Harness là một môi trường thực thi cục bộ, bạn cần lưu ý đến cách dự án xử lý dữ liệu. Theo tài liệu, mỗi hệ thống vận hành cục bộ yêu cầu người dùng tự quản lý các tệp cấu hình và dữ liệu phiên làm việc, đồng thời bạn nên tham khảo tệp SAFETY.md trong kho lưu trữ để hiểu rõ các cơ chế bảo mật, phạm vi dữ liệu được log và các quy định về quyền truy cập trước khi chạy bất kỳ agent nào trên máy cá nhân. Việc thiếu các đánh giá độc lập từ bên thứ ba đòi hỏi lập trình viên phải chủ động theo dõi các thông báo thay đổi từ kho lưu trữ chính thức để kịp thời điều chỉnh cấu hình và tránh các lỗi cấu trúc do cập nhật gây ra.

## Bước thực hành minh họa

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Khởi chạy Web UI nhanh qua npx

**Đầu vào:** Môi trường đã cài đặt Node.js

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Khởi động máy chủ Web UI tại \`http://127.0.0.1:3080\` và tự động mở trình duyệt mặc định.

**Kiểm tra:** Kiểm tra xem trang giao diện Web UI phản hồi thành công tại cổng 3080.

**Chuyển tiếp:** Chuyển sang kiểm tra cấu hình layer hoặc thao tác từ mã nguồn nếu cần tuỳ biến sâu hơn.

## Kết luận

DeepSeek Harness mang lại một góc nhìn mới mẻ về cách thiết kế agent harness thông qua mô hình plugin linh hoạt trên nền tảng Cordis. Dù việc khởi chạy nhanh qua npx hay build từ mã nguồn giúp nhà phát triển dễ dàng tiếp cận, giai đoạn developer preview đòi hỏi sự cẩn trọng trước các thay đổi phá vỡ tương thích. Việc nắm rõ cấu trúc layer và kiểm tra cấu hình bằng lệnh thực tế sẽ giúp bạn chủ động hơn khi thử nghiệm cục bộ.

## Giới hạn và lưu ý

- Dự án hiện đang ở giai đoạn developer preview nên cấu trúc API và cấu hình có thể thay đổi liên tục.
- Chưa có nhiều đánh giá độc lập từ bên thứ ba ngoài tài liệu chính thức của kho lưu trữ.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2027-01-01.

- 2. [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2027-01-01.

- 3. [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2027-01-01.
