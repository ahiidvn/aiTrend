# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Khám Phá DeepSeek Harness: Kiến Trúc Mọi Thứ Là Plugin Và Cách Khởi Chạy Thực Tế

Khi tìm kiếm một khung làm việc cho agent lập trình, các kỹ sư thường gặp phải những hệ thống đóng kín khó tuỳ biến. DeepSeek Harness (dsh) ra mắt như một giải pháp mã nguồn mở từ DeepSeek AI với triết lý thiết kế hoàn toàn khác biệt: mọi thành phần đều là plugin và được điều khiển bởi framework Cordis. Điều này đặt ra câu hỏi cho lập trình viên: cấu trúc này vận hành ra sao trong thực tế và liệu việc khởi chạy cục bộ có gặp trở ngại nào khi dự án vẫn đang trong giai đoạn phát triển nhanh?

## Kiến trúc 'Mọi thứ là plugin' dưới sự điều khiển của Cordis

DeepSeek Harness (dsh) được phát triển bởi DeepSeek AI dưới dạng một mã nguồn mở agent harness, nổi bật với triết lý thiết kế mọi thành phần đều là plugin và được điều khiển hoàn toàn bởi framework Cordis. Thay vì áp dụng một lớp lõi độc quyền hay cứng nhắc, kiến trúc này xử lý mọi khía cạnh từ bộ điều hợp mô hình, trình đăng ký công cụ, nhật ký phiên cho đến vòng lặp agent như các plugin có thể thay thế một cách linh hoạt.

Sự hiện diện của Cordis giúp các plugin đóng góp dịch vụ, sự kiện kiểu dữ liệu và hiệu ứng có thể đảo ngược vào một ngữ cảnh chia sẻ chung. Khi một plugin không còn nhu cầu sử dụng, các đăng ký sẽ tự động hoàn tác nhờ cơ chế quản lý hiệu ứng này. Mô hình này mang lại cho lập trình viên khả năng mở rộng hệ thống bằng cách gắn thêm plugin mà không cần can thiệp vào mã nguồn cốt lõi.

Trong bối cảnh xây dựng hệ thống agent tuỳ biến, việc phân tách các thành phần thành những plugin độc lập giúp giảm thiểu điểm nghẽn bảo trì khi mở rộng tính năng mới. Thay vì phải vá trực tiếp vào mã nguồn hệ thống, nhà phát triển có thể gắn kết thêm một plugin mới ngay cạnh các thành phần sẵn có thông qua ngữ cảnh chia sẻ của Cordis.

Tuy nhiên, dự án hiện vẫn đang trong giai đoạn phát triển ban đầu và chưa có sự đối chiếu đánh giá độc lập từ bên ngoài. Do đó, lập trình viên cần chủ động theo dõi các thay đổi cấu trúc trong tài liệu chính thức trước khi quyết định đưa vào môi trường vận hành thực tế.

## Tải mã nguồn, cài đặt gói phụ thuộc và build từ repository

Khi muốn can thiệp sâu vào cấu trúc hoặc theo dõi mã nguồn theo thời gian thực, việc chạy từ gói npm có thể không đáp ứng đủ nhu cầu tuỳ biến của lập trình viên. Thay vào đó, việc tải mã nguồn trực tiếp từ kho lưu trữ và build thủ công sẽ mang lại quyền kiểm soát hoàn toàn đối với môi trường cục bộ.

Để bắt đầu quá trình này, lập trình viên cần sử dụng công cụ quản lý gói pnpm cùng với hệ thống git để lấy toàn bộ mã nguồn của dự án về máy. Các thao tác cơ bản bao gồm việc clone repository, cài đặt các gói phụ thuộc và thực hiện lệnh build để chuẩn bị các tệp sản phẩm cần thiết cho hệ thống.

```bash
git clone https://github.com/deepseek-ai/deepseek-harness.git
cd deepseek-harness
pnpm install
pnpm run build
pnpm dsh web
```

Trong chuỗi thao tác này, lệnh pnpm run build đóng vai trò chuẩn bị các tệp sản phẩm cho kho lưu trữ, trong khi pnpm dsh web sẽ trực tiếp sử dụng các sản phẩm đã được build sẵn này mà không yêu cầu biên dịch lại từ đầu. Điều này giúp tiết kiệm đáng kể thời gian khởi động khi kiểm tra giao diện hoặc các thành phần plugin cục bộ, đồng thời đảm bảo mã nguồn bám sát các cập nhật mới nhất từ nhánh chính của dự án.

Việc lựa chọn phương thức build trực tiếp từ mã nguồn mang lại lợi thế lớn khi cần gỡ lỗi hoặc thêm các gói mở rộng chuyên biệt, nhưng cũng đòi hỏi môi trường phát triển phải được trang bị sẵn Node.js và trình quản lý gói pnpm tương thích. Thay vì chỉ phụ thuộc vào các gói phân phối sẵn trên registry công khai, các kỹ sư hệ thống có thể chủ động kiểm tra từng bước biên dịch thông qua lệnh pnpm run build để đảm bảo toàn bộ tệp sản phẩm được tạo ra một cách chính xác trước khi khởi chạy dịch vụ cục bộ. Để xác minh kết quả, lập trình viên có thể kiểm tra thư mục sản phẩm sau khi quá trình build hoàn tất và thực thi lệnh pnpm dsh web nhằm xác nhận rằng ứng dụng khởi động thành công mà không gặp lỗi thiếu tệp phụ thuộc. Phương pháp này đặc biệt hữu ích trong các kịch bản kiểm tra tích hợp liên tục hoặc khi cần tuỳ chỉnh sâu các lớp dịch vụ do Cordis quản lý trước khi đưa vào môi trường vận hành thực tế.

## Cấu trúc profile, bundle và cách kiểm tra cây cấu hình boot

Mỗi phiên bản chạy của DeepSeek Harness được hình thành từ một cây plugin tổng hợp khi khởi động thông qua các lớp được sắp xếp theo một thứ tự cố định. Việc quản lý các thành phần này dựa trên khái niệm profile và bundle, trong đó profile đại diện cho một tập hợp cấu hình được lưu trữ tại thư mục chính của harness.

Để đảm bảo hệ thống nhận diện chính xác các lớp dịch vụ và thành phần được kích hoạt trước khi đưa vào môi trường vận hành thực tế, việc kiểm tra cấu trúc cây cấu hình là một bước nghiệm thu quan trọng. Lệnh kiểm tra cấu hình cho phép lập trình viên quan sát trực quan toàn bộ thứ tự và các tham số áp dụng.

```bash
dsh --profile web --dump-config
```

Thông qua kết quả trả về từ lệnh trên, các kỹ sư có thể rà soát lại các gói bundle đang được xếp chồng và kiểm tra xem cấu hình profile có khớp với yêu cầu triển khai cục bộ hay không. Điều này giúp kiểm soát chặt chẽ các thay đổi trước khi tiến hành tích hợp các plugin mở rộng bên ngoài.

Quá trình khởi động của hệ thống phụ thuộc vào việc các lớp plugin được sắp xếp theo một thứ tự cố định, trong đó mỗi profile sẽ liệt kê các bundle mà nó tích hợp và lưu trữ các tệp cấu hình patch tương ứng. Khi thực hiện lệnh kiểm tra cây cấu hình, lập trình viên có thể đánh giá trực quan thứ tự áp dụng của các lớp dịch vụ để đảm bảo không có xung đột giữa các module cốt lõi và các plugin mở rộng bên ngoài. Nếu cấu hình profile không khớp với cấu hình mong đợi, hệ thống có thể không nhận diện đúng các thành phần như bộ điều hợp mô hình hoặc trình đăng ký công cụ. Do đó, việc chạy lệnh chẩn đoán này trước mỗi lần thay đổi profile giúp các kỹ sư kiểm soát chặt chẽ trạng thái cấu hình boot, giảm thiểu rủi ro phát sinh lỗi vận hành do sai lệch thứ tự lớp.

## Giới hạn trong giai đoạn developer preview và bài toán tương thích

Việc DeepSeek Harness đang ở giai đoạn phát triển đầu tiên đồng nghĩa với việc lập trình viên cần chuẩn bị tâm lý đối mặt với những thay đổi có khả năng phá vỡ tính tương thích trong các bản cập nhật tiếp theo. Tài liệu chính thức đã ghi rõ rằng dự án đang nằm ở giai đoạn developer preview và lặp nhanh, do đó cấu trúc plugin hoặc các cờ lệnh có thể được điều chỉnh bất cứ lúc nào mà không duy trì cam kết tương thích ngược nghiêm ngặt.

Khi đưa các công cụ mã nguồn mở mới nổi vào quy trình làm việc hoặc hệ thống thử nghiệm cục bộ, điều quan trọng là phải thường xuyên theo dõi các thông báo từ kho lưu trữ chính thức và tham gia cộng đồng qua các kênh hỗ trợ được khuyến nghị để nắm bắt kịp thời các bản vá lỗi cũng như thay đổi cấu trúc.

Chưa có đánh giá độc lập ngoài phạm vi tài liệu chính thức của dự án. Do đó, mọi ứng dụng thực tế trên môi trường sản xuất cần được cân nhắc kỹ lưỡng trước những thay đổi kiến trúc tiềm ẩn từ phía nhà phát triển.

Mặc dù kiến trúc mọi thứ là plugin mang lại sự linh hoạt tuyệt đối cho việc mở rộng tính năng, việc dự án đang trong giai đoạn phát triển đầu tiên đồng nghĩa với việc các bản cập nhật trong tương lai có thể mang lại những thay đổi phá vỡ tính tương thích ngược. Khi áp dụng các công cụ này vào quy trình thử nghiệm cục bộ, các nhóm phát triển cần duy trì thói quen theo dõi sát sao kho lưu trữ chính thức và tham gia thảo luận qua các kênh cộng đồng để nắm bắt kịp thời các bản vá lỗi cũng như thông báo thay đổi kiến trúc. Việc không cập nhật kịp thời các cấu trúc plugin mới có thể dẫn đến lỗi xung đột khi nâng cấp phiên bản. Do đó, mọi quyết định tích hợp sâu vào hệ thống sản xuất cần được cân nhắc cẩn trọng dựa trên mức độ ổn định thực tế của từng bản phát hành.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Khởi chạy Web UI từ npm

**Đầu vào:** Yêu cầu cài đặt sẵn Node.js trên máy

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Khởi động máy chủ Web UI tại \`http://127.0.0.1:3080\` mặc định

**Kiểm tra:** Kiểm tra trình duyệt tự động mở hoặc truy cập địa chỉ cổng 3080

**Chuyển tiếp:** Chuyển sang bước kiểm tra cấu hình profile nếu cần tinh chỉnh sâu hơn

### Bước 2: Build và chạy từ mã nguồn repository

**Đầu vào:** Mã nguồn clone từ GitHub và pnpm đã được cài đặt

**Lệnh thực thi:**

```bash
git clone https://github.com/deepseek-ai/deepseek-harness.git && cd deepseek-harness && pnpm install && pnpm run build && pnpm dsh web
```

**Đầu ra mong đợi:** Hoàn tất cài đặt gói, tạo bản build thành công và chạy ứng dụng dsh web

**Kiểm tra:** Xác nhận các gói phụ thuộc không báo lỗi và dịch vụ phản hồi chính xác

**Chuyển tiếp:** Tiến hành kiểm tra cây cấu hình hệ thống bằng lệnh dump-config

### Bước 3: Kiểm tra cây cấu hình profile boot

**Đầu vào:** Môi trường dòng lệnh tại thư mục dự án

**Lệnh thực thi:**

```bash
dsh --profile web --dump-config
```

**Đầu ra mong đợi:** In ra toàn bộ cấu trúc cây plugin và các lớp được tổng hợp khi khởi động

**Kiểm tra:** Đối chiếu các hàng cấu hình được liệt kê để sẵn sàng thay thế bằng patch cá nhân

**Chuyển tiếp:** Hoàn tất quá trình khảo sát cấu trúc agent cục bộ

## Kết luận

DeepSeek Harness mang đến một góc nhìn mới về tính linh hoạt trong thiết kế agent nhờ mô hình mọi thứ là plugin dựa trên Cordis. Dù việc khởi chạy qua npm hay clone mã nguồn rất thuận tiện cho việc kiểm tra giao diện cục bộ, lập trình viên vẫn cần lưu ý rằng dự án đang trong giai đoạn developer preview. Việc nắm vững cấu trúc profile và kiểm tra cấu hình boot sẽ giúp giảm thiểu rủi ro khi tích hợp các tuỳ biến riêng.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn developer preview nên có thể xuất hiện các thay đổi phá vỡ tính tương thích.
- Chưa có đánh giá hiệu năng dài hạn ngoài phạm vi tài liệu chính thức từ nhà phát triển.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-31.

- 2. [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-31.

- 3. [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2026-12-31.
