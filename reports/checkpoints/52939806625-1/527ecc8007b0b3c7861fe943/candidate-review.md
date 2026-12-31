# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## GitHub - deepseek-ai/deepseek-harness: DeepSeek Harness: Everything is a Plugin.

Khi tìm hiểu về các bộ khung lập trình thông minh (agent harness), điều mình quan tâm không chỉ là tốc độ phản hồi mà còn là cách tổ chức các lớp thành phần bên dưới. DeepSeek Harness (dsh) xuất hiện như một mã nguồn mở xây dựng trên triết lý mọi thứ là plugin và được điều khiển bởi Cordis. Tuy nhiên, việc dự án đang nằm ở giai đoạn developer preview đòi hỏi lập trình viên phải nắm rõ các rủi ro thay đổi tương thích trước khi đưa vào thử nghiệm thực tế trên môi trường cục bộ.

## Kiến trúc Everything-is-a-Plugin và nền tảng Cordis

Khi tìm hiểu cách vận hành của các bộ khung lập trình thông minh, điều mình quan tâm trước hết là lớp nền tảng chịu trách nhiệm kết nối các thành phần rời rạc. DeepSeek Harness được xây dựng trên triết lý mọi thứ là plugin và vận hành dựa trên Cordis, một kiến trúc cho phép các plugin đóng góp dịch vụ, sự kiện có kiểu dữ liệu rõ ràng và các hiệu ứng có thể đảo ngược vào một không gian ngữ cảnh chung.

Trong mô hình này, không có một lõi độc quyền nào phải vá víu thủ công mà thay vào đó mọi thành phần cốt lõi từ bộ điều hợp mô hình, trình quản lý công cụ, bản ghi phiên làm việc cho đến vòng lặp tác nhân đều là các plugin độc lập. Điều này đồng nghĩa với việc nhà phát triển có thể thay thế bất kỳ thành phần nào chỉ thông qua lớp cấu hình mà không cần sửa đổi mã nguồn bên trong.

Việc mở rộng hệ thống được thực hiện bằng cách gắn kết một plugin mới đứng cạnh các plugin hiện có, trong đó các đăng ký đóng vai trò là hiệu ứng tự động thu hồi khi plugin bị gỡ tải. Cơ chế này giúp giữ cho cấu trúc tổng thể luôn gọn gàng, giảm thiểu xung đột giữa các thành phần mở rộng và mang lại sự linh hoạt cao khi xây dựng các ứng dụng tác nhân phức tạp.

## Điều kiện tiên quyết và rủi ro ở giai đoạn Developer Preview

Bên cạnh tính linh hoạt từ kiến trúc plugin, lập trình viên cần đặc biệt lưu ý đến trạng thái phát triển của dự án khi tiếp cận. DeepSeek Harness hiện vẫn đang trong giai đoạn phát triển ban đầu và tiến hành cải tiến với tốc độ rất nhanh, điều này kéo theo hệ quả tất yếu là sẽ xuất hiện các thay đổi phá vỡ tính tương thích giữa các phiên bản.

Sự thay đổi liên tục này đòi hỏi các đội ngũ phát triển khi áp dụng vào môi trường thực tế phải theo dõi sát sao nhật ký thay đổi và các tài liệu kỹ thuật đi kèm để tránh tình trạng hệ thống bị lỗi đột ngột sau khi cập nhật gói phụ thuộc. Việc nắm bắt rõ giới hạn của giai đoạn developer preview giúp lập trình viên chủ động hơn trong việc đánh giá rủi ro, từ đó xây dựng các lớp kiểm thử và phương án dự phòng phù hợp trước khi đưa vào các tác vụ quan trọng.

Việc dự án đang ở giai đoạn đầu và tiến hành cải tiến với tốc độ rất nhanh đặt ra yêu cầu kỹ thuật nghiêm ngặt về quản lý phiên bản phụ thuộc. Khi nhà phát triển nâng cấp các gói cốt lõi, các thay đổi phá vỡ tính tương thích có thể ảnh hưởng trực tiếp đến cấu trúc plugin hoặc tệp cấu hình Cordis sẵn có. Để xác minh tính ổn định trước khi cập nhật trên diện rộng, nhóm phát triển nên thực hiện quy trình kiểm tra trên môi trường thử nghiệm riêng biệt và theo dõi sát sao nhật ký thay đổi chính thức. Nếu xảy ra sự cố không tương thích, phương án dự phòng an toàn là cố định phiên bản gói phụ thuộc trong package.json và kiểm tra lại toàn bộ cây cấu hình boot thông qua công cụ dòng lệnh được hỗ trợ.

## Khởi chạy nhanh giao diện Web UI thông qua npm

Khi muốn kiểm tra nhanh giao diện mà không cần thiết lập môi trường phát triển phức tạp từ kho mã nguồn, phương án kích hoạt trực tiếp thông qua gói phân phối trên npm là lựa chọn tối ưu.

Sau khi cài đặt Node.js trên máy cá nhân, lệnh npx @deepseek-ai/dsh web sẽ tự động tải và khởi chạy ứng dụng, mặc định mở giao diện Web UI tại địa chỉ cục bộ cùng trình duyệt mặc định của hệ thống.

Trong trường hợp làm việc qua kết nối từ xa như SSH, máy chủ sẽ chỉ in ra URL của máy chủ do cổng chuyển tiếp do ứng dụng khách hoặc trình soạn thảo quản lý, kèm theo cờ tùy chọn --no-open nếu muốn ngăn trình duyệt tự động bật lên.

Khi triển khai trên môi trường máy chủ từ xa qua kết nối SSH, hành vi mặc định tự động bật trình duyệt sẽ không thể hoạt động do cổng chuyển tiếp được quản lý trực tiếp bởi ứng dụng khách hoặc trình soạn thảo của người dùng. Để kiểm soát chính xác tình huống này, lập trình viên nên bổ sung cờ tùy chọn --no-open vào câu lệnh khởi chạy từ npm nhằm mục đích ngăn chặn hoàn toàn việc trình duyệt tự động kích hoạt trên máy chủ không có giao diện đồ họa. Phương án kiểm chứng thực tế cho kịch bản này là quan sát dòng thông báo URL hiển thị trên terminal, sau đó sử dụng trình duyệt ở máy cá nhân để truy cập thủ công vào địa chỉ cổng mạng tương ứng nhằm xác nhận dịch vụ Web UI đang phản hồi ổn định.

## Xây dựng và chạy ứng dụng trực tiếp từ mã nguồn

Đối với các nhà phát triển cần can thiệp sâu hơn vào mã nguồn hoặc muốn tự tay biên dịch, việc thao tác trực tiếp từ kho lưu trữ GitHub là quy trình tiêu chuẩn.

Quy trình bắt đầu bằng việc nhân bản kho lưu trữ về máy bằng lệnh git clone, sau đó cài đặt các gói phụ thuộc bằng pnpm trước khi thực thi lệnh biên dịch để chuẩn bị các tệp định dạng cần thiết cho môi trường.

Sau khi quá trình build hoàn tất, lệnh pnpm dsh web sẽ tận dụng các tài nguyên vừa được biên dịch sẵn để khởi động ứng dụng mà không cần phải thực hiện lại thao tác build từ đầu, giúp tiết kiệm thời gian chờ đợi trong quá trình kiểm thử.

Việc quản lý các gói phụ thuộc và quá trình biên dịch trong môi trường mã nguồn mở yêu cầu sử dụng gói công cụ pnpm để đảm bảo tính đồng bộ của cấu trúc thư mục. Nhà phát triển có thể theo dõi quá trình biên dịch thông qua các tệp định dạng được tạo ra từ lệnh pnpm run build trước khi gọi lệnh pnpm dsh web. Nếu xảy ra lỗi thiếu phụ thuộc do phiên bản Node.js không tương thích, nhà phát triển cần kiểm tra lại môi trường cục bộ hoặc đối chiếu với tài liệu hướng dẫn phát triển để tránh tình trạng hệ thống phải tiến hành biên dịch lại toàn bộ từ đầu một cách tốn kém thời gian.

## Kiểm tra cấu hình boot và thành phần profile

Khi làm việc với các hệ thống mã nguồn mở phức tạp, việc nắm bắt cấu hình thực tế đóng vai trò cốt lõi để tránh các lỗi vận hành ngầm. Để giải quyết bài toán này, DeepSeek Harness cung cấp công cụ dòng lệnh cho phép kiểm tra trực quan cây cấu hình mà máy đang khởi chạy.

Cụ thể, lập trình viên có thể sử dụng lệnh dsh --profile web --dump-config để xuất toàn bộ cấu hình hệ thống ra màn hình.

Lệnh này giúp rà soát lại các thông số boot, các lớp profile cũng như các bundle được nạp vào bộ nhớ trước khi tiến hành các bước tinh chỉnh sâu hơn. Việc thực thi lệnh kiểm tra này tạo ra căn cứ xác thực để đảm bảo môi trường cục bộ đang vận hành đúng theo các thông số thiết kế đã được khai báo trong tệp cấu hình của hệ thống.

Công cụ kiểm tra cấu hình hệ thống thông qua tham số dòng lệnh đóng vai trò then chốt trong việc gỡ lỗi các lớp profile phức tạp trước khi đưa vào vận hành chính thức. Khi thực hiện lệnh dsh --profile web --dump-config, hệ thống sẽ xuất toàn bộ cây cấu hình kết hợp từ các lớp theo thứ tự ưu tiên đã định sẵn trong môi trường cục bộ. Kịch bản kiểm chứng tối ưu là so sánh tệp kết quả xuất ra với cấu hình mong đợi trong tài liệu hướng dẫn để đảm bảo không có thành phần bundle nào bị thiếu hoặc ghi đè nhầm, từ đó loại bỏ sớm các rủi ro tiềm ẩn liên quan đến sai lệch thông số khởi động.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Khởi chạy Web UI qua npm

**Đầu vào:** Môi trường có cài đặt Node.js

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Khởi động Web UI tại \`http://127.0.0.1:3080\` và mở trình duyệt mặc định.

**Kiểm tra:** Kiểm tra phản hồi của dịch vụ tại cổng 3080.

**Chuyển tiếp:** Chuyển sang kiểm tra cấu hình hệ thống nếu cần.

### Bước 2: Khởi chạy từ mã nguồn

**Đầu vào:** Kho mã nguồn git đã được clone

**Lệnh thực thi:**

```bash
git clone https://github.com/deepseek-ai/deepseek-harness.git && cd deepseek-harness && pnpm install && pnpm run build && pnpm dsh web
```

**Đầu ra mong đợi:** Chuẩn bị các gói sản phẩm và chạy dịch vụ web từ mã nguồn đã build.

**Kiểm tra:** Xác nhận quá trình build hoàn tất và dịch vụ phản hồi.

**Chuyển tiếp:** Hoàn tất thiết lập môi trường phát triển cục bộ.

### Bước 3: Kiểm tra cấu hình boot

**Đầu vào:** Môi trường dòng lệnh với dsh đã sẵn sàng

**Lệnh thực thi:**

```bash
dsh --profile web --dump-config
```

**Đầu ra mong đợi:** In ra cây cấu hình profile và các hàng Cordis đang hoạt động trên máy.

**Kiểm tra:** Đối chiếu cấu hình xuất ra với tài liệu profile template.

**Chuyển tiếp:** Sẵn sàng tùy chỉnh patch file theo nhu cầu.

## Kết luận

Lựa chọn giữa khởi chạy nhanh qua npm để thử nghiệm giao diện Web UI hoặc clone mã nguồn để phát triển cục bộ đòi hỏi lập trình viên phải đánh giá đúng giai đoạn developer preview. Việc hiểu rõ cách cấu thành lớp plugin và kiểm tra cấu hình boot giúp kiểm soát tốt hơn các thay đổi trong quá trình xây dựng hệ thống agent.

## Giới hạn và lưu ý

- Dự án đang ở giai đoạn phát triển ban đầu và có thể phát sinh các thay đổi phá vỡ tính tương thích.
- Chưa có đánh giá kiểm chứng độc lập trên quy mô lớn ngoài tài liệu chính thức từ nhà phát triển.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-31.

- 2. [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-31.

- 3. [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2026-12-31.
