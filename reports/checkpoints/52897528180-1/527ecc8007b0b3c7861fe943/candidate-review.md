# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## DeepSeek Harness: Khám phá kiến trúc mọi thứ là plugin và cách vận hành local

Khi tìm hiểu về các bộ khung agent (agent harness) mã nguồn mở, điều mình quan tâm là cách dự án tổ chức các thành phần cốt lõi để tránh việc dính chặt vào một cấu trúc cứng nhắc. DeepSeek Harness (dsh) do DeepSeek AI phát triển chọn một lối đi đáng chú ý: xây dựng toàn bộ hệ thống dựa trên mô hình mọi thứ là plugin, vận hành thông qua framework Cordis. Tuy nhiên, dự án hiện đang ở giai đoạn developer preview và lặp phiên bản rất nhanh, đồng nghĩa với việc các thay đổi phá vỡ tính tương thích ngược có thể xuất hiện bất cứ lúc nào. Bài viết này sẽ phân tích cơ chế cấu hình lớp, cách khởi chạy ứng dụng cục bộ và những giới hạn thực tế khi tiếp cận công cụ này.

## Kiến trúc Cordis và triết lý mọi thứ là plugin

Điều mình thấy thú vị nhất khi tiếp cận DeepSeek Harness (dsh) chính là việc xóa bỏ hoàn toàn lớp lõi đặc quyền. Thông thường, các bộ khung agent sẽ có một nhân trung tâm nắm giữ các quyền hạn tối cao, nhưng dsh lại chọn kiến trúc nơi mọi thứ đều là một plugin. Sức mạnh này đến từ framework Cordis, vốn được thiết kế để các thành phần như adapter mô hình, registry công cụ hay vòng lặp agent đều chỉ là những plugin ngang hàng. Chúng đóng góp dịch vụ, các sự kiện có kiểu dữ liệu (typed events) và các hiệu ứng có thể đảo ngược vào một ngữ cảnh chia sẻ chung.

Trong kiến trúc này, bạn không cần phải vá hay can thiệp vào một nhân hệ thống cố định nào cả. Thay vào đó, việc mở rộng dsh đơn giản là gắn thêm một plugin bên cạnh những cái hiện có. Các đăng ký dịch vụ của plugin được coi như những hiệu ứng, và khi plugin đó dừng hoạt động, các hiệu ứng này sẽ tự động được gỡ bỏ (unwind). Điều này giúp hệ thống giữ được tính module hóa rất cao, nhưng cũng đi kèm với thách thức là mọi thành phần đều có thể được thay thế thông qua cấu hình, buộc lập trình viên phải nắm rõ cách chúng kết nối với nhau thay vì chỉ sử dụng các API cứng nhắc. Một hệ thống vận hành dsh thực chất là một cây plugin được soạn thảo lúc khởi động từ các lớp có thứ tự cố định, cho phép bất kỳ phần nào của sản phẩm cũng có thể thay thế được.

## Khởi chạy Web UI từ npm hoặc mã nguồn

Nếu bạn muốn bắt đầu ngay mà không muốn clone toàn bộ mã nguồn về máy, lệnh npx là cách nhanh nhất. Bằng cách chạy `npx @deepseek-ai/dsh web`, hệ thống sẽ khởi động Web UI mặc định tại cổng 127.0.0.1:3080. Với những bạn đang làm việc trên môi trường cục bộ, lệnh này đủ để mở giao diện trong trình duyệt ngay lập tức. Đây là một điểm cộng cho việc trải nghiệm nhanh, giúp mình kiểm tra cách vận hành của các plugin mà không cần phải thiết lập môi trường phát triển phức tạp ngay từ đầu.

Trong trường hợp bạn cần tùy chỉnh sâu hoặc đóng góp vào dự án, việc chạy từ mã nguồn là lựa chọn bắt buộc. Quy trình bao gồm việc clone repository, cài đặt các gói phụ thuộc bằng pnpm, và thực hiện build các artifacts trước khi khởi chạy. Một điểm cần lưu ý là lệnh `pnpm run build` sẽ chuẩn bị các thành phần cần thiết, sau đó `pnpm dsh web` sẽ sử dụng trực tiếp các kết quả đã build thay vì phải xây dựng lại từ đầu. Sự phân tách này giúp tiết kiệm thời gian đáng kể khi bạn đang trong quá trình thử nghiệm thay đổi trên mã nguồn.

Việc lựa chọn giữa npx và chạy từ nguồn không chỉ dừng lại ở sự tiện lợi mà còn nằm ở mục tiêu công việc. Nếu bạn chỉ cần kiểm chứng giao diện hoặc các plugin có sẵn, npx đáp ứng đủ yêu cầu mà không làm rác môi trường làm việc của bạn. Ngược lại, khi bạn đang phát triển các plugin tùy chỉnh (dsh-plugin), việc biên dịch từ mã nguồn cho phép bạn theo dõi sự thay đổi của cấu trúc Cordis một cách rõ ràng nhất. Trước khi chạy, mình thường kiểm tra kỹ tài liệu `CONTRIBUTING.md` để đảm bảo các yêu cầu về phiên bản Node.js và quản lý gói pnpm đã được đáp ứng, tránh các lỗi xung đột phụ thuộc khó chịu trong môi trường cục bộ.

## Cấu trúc Profile, Bundle và thứ tự lớp cấu hình

Khi làm việc với DeepSeek Harness, việc hiểu cách cấu trúc hệ thống khởi tạo qua Profile và Bundle là rất quan trọng để quản lý môi trường local. Một Profile được định nghĩa là sự kết hợp các Bundle đã được đặt tên, lưu trữ tại thư mục Harness home của người dùng. Các Profile này đóng vai trò như các bản mẫu (templates) giúp xếp chồng các lớp cấu hình theo một thứ tự cố định. Điểm thú vị là mỗi Bundle đóng vai trò là một định dạng phân phối cho các hàng cấu hình Cordis và mã nguồn mà chúng gắn vào, cho phép các lớp phía trên có khả năng thay đổi hoặc ghi đè cấu hình của các lớp bên dưới. Theo tài liệu dự án, một Bundle là hình thức phân phối cho các cấu hình Cordis và mã nguồn mà chúng gắn vào, giúp nội dung bên trong vẫn có thể được điều chỉnh (patchable) bởi các lớp ở trên cao hơn.

Trong cơ chế vận hành này, các lớp được áp dụng trên một danh sách mục nhập trống theo thứ tự cố định. Nếu không kích hoạt chế độ theo dõi cấu hình (HMR), mọi thay đổi chỉ có hiệu lực sau khi khởi động lại ứng dụng. Điều này đòi hỏi người vận hành phải có quy trình nghiệm thu chặt chẽ khi muốn thay đổi bất kỳ thành phần nào trong hệ thống. Để kiểm tra chính xác cấu hình nào đang được áp dụng trên máy, bạn có thể thực hiện lệnh `dsh --profile web --dump-config`. Việc này giúp bạn quan sát toàn bộ cây cấu hình mà hệ thống thiết lập khi khởi động. Đây là phương pháp hiệu quả để xác nhận các thiết lập của bạn trước khi đưa vào các môi trường phức tạp hơn, vì mọi dòng kết xuất ra đều có thể được thay thế bằng một bản vá (patch) do chính bạn tạo ra.

## Giới hạn trong giai đoạn Developer Preview và cách kiểm tra

Mặc dù kiến trúc plugin của DeepSeek Harness mang lại khả năng tùy biến cao, bạn cần hết sức thận trọng vì dự án hiện vẫn đang trong giai đoạn phát triển developer preview. Các nhà phát triển đã cảnh báo rõ ràng rằng hệ thống đang được lặp phiên bản rất nhanh, điều này kéo theo rủi ro tiềm ẩn về các thay đổi phá vỡ tính tương thích ngược. Do đó, mình không khuyến nghị đưa cấu hình này vào các hệ thống vận hành chính thức nếu bạn không có phương án dự phòng hoặc kế hoạch cập nhật thường xuyên.

Để đảm bảo an toàn khi nghiệm thu cấu hình, hãy luôn tham khảo tài liệu bảo mật đi kèm dự án trước khi chạy. Cách tốt nhất để đối chiếu là kiểm tra cấu hình thực tế bằng các lệnh kết xuất mà hệ thống hỗ trợ, thay vì giả định rằng các tùy chọn từ phiên bản trước sẽ giữ nguyên. Khi gặp lỗi, việc kiểm tra lại các thiết lập trong file cấu hình và so sánh với trạng thái mặc định của Profile là bước đi an toàn nhất để xác định xem lỗi nằm ở cấu hình tùy chỉnh của bạn hay do các thay đổi từ framework lõi.

Một cách cụ thể để giám sát cấu hình hệ thống là sử dụng lệnh kết xuất cấu hình của chương trình để xem cấu hình mà máy của bạn thực sự khởi tạo. Việc thực hiện lệnh `dsh --profile web --dump-config` cho phép bạn quan sát cấu hình đã được xử lý sau khi áp dụng các lớp, từ đó giúp đối chiếu trực tiếp các thiết lập với tài liệu kỹ thuật của dự án. Nếu một hàng cấu hình nào đó được in ra từ kết quả này, nó có nghĩa là bạn có thể thay thế nó bằng một bản vá (patch) của riêng mình để tùy chỉnh hành vi mà không làm thay đổi lõi hệ thống. Đây là cách làm dựa trên kiến trúc plugin của Cordis, nơi mỗi lớp cấu hình được xếp chồng một cách cố định và có thể ghi đè lẫn nhau.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Khởi chạy Web UI qua npm

**Đầu vào:** Môi trường đã cài đặt Node.js

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Tiến trình khởi chạy Web UI và hiển thị địa chỉ cục bộ (thường tại 127.0.0.1:3080) trong terminal.

**Kiểm tra:** Kiểm tra bằng cách truy cập 127.0.0.1:3080 trên trình duyệt hoặc xác nhận thông báo phản hồi từ terminal sau khi chạy lệnh.

**Chuyển tiếp:** Tiếp tục kiểm tra cấu trúc cấu hình và các tệp profile bằng cách sử dụng lệnh dump-config.

### Bước 2: Kiểm tra cấu hình hệ thống đang thực thi

**Đầu vào:** Thư mục dự án hoặc môi trường đã cài đặt CLI

**Lệnh thực thi:**

```bash
dsh --profile web --dump-config
```

**Đầu ra mong đợi:** Kết xuất cây cấu hình và các hàng dịch vụ đang được áp dụng tại thời điểm khởi động.

**Kiểm tra:** Đảm bảo cấu hình trả về khớp với các lớp bundle và profile đã định nghĩa.

**Chuyển tiếp:** Hoàn tất việc rà soát môi trường local trước khi tiến hành các bước phát triển tiếp theo.

## Kết luận

Việc tiếp cận DeepSeek Harness đòi hỏi sự cẩn trọng nhất định do dự án vẫn đang trong giai đoạn developer preview với nhịp độ thay đổi nhanh. Dù cấu trúc mọi thứ là plugin mang lại sự linh hoạt cao trong việc thay thế các bộ điều hợp mô hình hay hệ thống nhật ký, việc nắm rõ cách cấu hình profile và kiểm tra trạng thái thông qua công cụ dòng lệnh là bước đệm cần thiết trước khi tích hợp sâu hơn vào quy trình làm việc.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn developer preview, vì vậy các thay đổi phá vỡ tính tương thích ngược có thể xuất hiện thường xuyên.
- Tài liệu và cấu trúc bên trong có thể thay đổi nhanh theo nhịp phát triển của nhóm tác giả.
- Chưa bao gồm các cam kết về hiệu năng thương mại hoặc độ ổn định ở quy mô lớn.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-31.

- [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-31.

- [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2026-12-31.
