# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Khám phá DeepSeek Harness: Khi mọi thành phần đều là Plugin

Trong thế giới phát triển agent, việc sửa đổi trực tiếp vào lõi hệ thống thường dẫn đến sự cứng nhắc và khó bảo trì. DeepSeek Harness (dsh) thay đổi cuộc chơi bằng triết lý "tất cả đều là plugin". Thay vì một lõi nguyên khối, mọi thành phần như adapter mô hình, registry công cụ hay vòng lặp agent đều là các plugin độc lập được vận hành bởi framework Cordis. Điều này giúp các nhà phát triển lắp ghép và tùy biến hệ thống mà không cần can thiệp vào lõi, tạo tiền đề cho sự linh hoạt trong phát triển agent tùy chỉnh.

## Cơ chế kiến trúc Plugin và framework Cordis

Điều mình quan tâm khi tìm hiểu về DeepSeek Harness (dsh) chính là cách nó định nghĩa lại khái niệm 'agent framework' truyền thống. Thay vì xây dựng một hệ thống nguyên khối khó can thiệp, dsh dựa trên triết lý mọi thành phần đều là plugin. Cốt lõi của hệ thống này là framework Cordis, một kiến trúc được thiết kế để quản lý các dịch vụ, sự kiện và hiệu ứng trong một ngữ cảnh chia sẻ.

Sự khác biệt quan trọng ở đây là Cordis không coi các plugin như những mô-đun phần mềm tách biệt thông thường. Thay vào đó, mỗi phần của sản phẩm, từ adapter mô hình, registry công cụ cho đến vòng lặp agent, đều được coi là một plugin có thể thay thế được thông qua cấu hình. Điều này có nghĩa là không có một 'lõi đặc quyền' nào mà bạn phải vá lỗi trực tiếp. Bạn chỉ cần gắn thêm một plugin vào bên cạnh các plugin khác, và hệ thống sẽ tự động quản lý các phụ thuộc này qua cơ chế của Cordis. Cách tiếp cận này giúp việc tùy biến hệ thống trở nên linh hoạt hơn, cho phép nhà phát triển mở rộng tính năng mà không cần phải can thiệp sâu vào cấu trúc cốt lõi.

Bản thân Cordis đóng vai trò là khung vận hành (framework), nơi các plugin đóng góp các dịch vụ (services), sự kiện có kiểu dữ liệu (typed events) và các hiệu ứng có thể đảo ngược (reversible effects) vào một ngữ cảnh chung. Việc hiểu Cordis là tiền đề bắt buộc, bởi vì nếu không, bạn sẽ khó nắm bắt được cách các plugin gắn kết và tương tác với nhau khi hệ thống khởi động. Đây không chỉ là việc lắp ghép các khối, mà là sự phối hợp của các lớp (layer) được sắp xếp chặt chẽ để tạo thành một cây plugin hoàn chỉnh tại thời điểm boot.

## Khởi chạy và thiết lập môi trường

Để bắt đầu khám phá DeepSeek Harness mà không cần tốn công cấu hình phức tạp, bạn có thể khởi chạy nhanh giao diện Web UI cục bộ ngay từ terminal. Nhờ vào cơ chế phân phối qua npm, bạn chỉ cần một câu lệnh duy nhất để hệ thống tự động tải và kích hoạt dịch vụ tại cổng `127.0.0.1:3080` mà không bắt buộc phải clone toàn bộ mã nguồn. Việc thực thi `npx @deepseek-ai/dsh web` là cách nhanh nhất để quan sát cách các thành phần agent vận hành trong môi trường thực tế mà không cần thiết lập hạ tầng phức tạp. Cần lưu ý rằng nếu bạn chạy qua kết nối SSH, hệ thống chỉ hiển thị URL của host thay vì tự động mở trình duyệt, điều này hoàn toàn bình thường do quyền kiểm soát địa chỉ chuyển tiếp thuộc về client cục bộ.

Nếu bạn có ý định can thiệp sâu vào kiến trúc hoặc xây dựng môi trường phát triển chuyên nghiệp, việc clone trực tiếp từ kho mã nguồn là lựa chọn ưu việt hơn. Quy trình này đòi hỏi máy trạm đã cài đặt `pnpm`, sau đó bạn cần thực hiện `pnpm install` để tải các phụ thuộc và `pnpm run build` để biên dịch các artifact cần thiết. Cách tiếp cận này giúp bạn kiểm soát hoàn toàn các tệp cấu hình và tài nguyên cục bộ trước khi khởi chạy ứng dụng bằng `pnpm dsh web`. Dù chọn cách nào, hãy luôn ghi nhớ rằng dự án vẫn đang trong giai đoạn developer preview, vì vậy việc thực hiện lại các lệnh build thường xuyên là cần thiết để cập nhật những thay đổi mới nhất từ mã nguồn gốc, tránh các xung đột tiềm ẩn do tốc độ lặp lại rất cao của dự án.

## Kiểm chứng cấu trúc với Profile và Dump Config

Khi làm việc với các hệ thống plugin phức tạp, câu hỏi thường trực không phải là làm thế nào để khởi chạy, mà là làm sao để kiểm soát chính xác những gì đang được nạp vào bộ nhớ. Với DeepSeek Harness, bạn không cần phải đoán mò hay lục tìm trong hàng tá tệp cấu hình rời rạc. Cơ chế của nó dựa trên các cấu trúc lớp (layer) được phối hợp chặt chẽ tại thời điểm khởi động, cho phép bạn trích xuất sơ đồ cấu hình thực tế để đối chiếu với kỳ vọng ban đầu.

Cách hiệu quả nhất để thực hiện việc này là sử dụng lệnh `dsh --profile web --dump-config`. Thay vì chỉ quan sát giao diện người dùng, lệnh này sẽ xuất ra nội dung cấu hình thực tế mà hệ thống đã nạp dựa trên các profile và bundle đã chọn. Điều mình quan tâm ở đây là cách các lớp (layer) ghi đè hoặc bổ sung lẫn nhau theo thứ tự xác định; đây chính là lúc bạn thấy được thứ tự ưu tiên của các plugin từ adapter mô hình cho đến registry công cụ. Nếu bạn phát hiện một thành phần không đúng như mong đợi, việc xuất file cấu hình YAML này giúp bạn xác định ngay lớp nào đang chiếm quyền ưu tiên hoặc cấu hình nào chưa được nạp đúng cách, thay vì phải mò mẫm trong mã nguồn.

Việc nghiệm thu không chỉ dừng lại ở lệnh xuất cấu hình. Bạn có thể sử dụng kết quả từ `dsh --profile web --dump-config` để so sánh với sơ đồ plugin dự kiến trong tài liệu kiến trúc. Đối với các lập trình viên đang xây dựng hệ thống tùy biến, việc kiểm tra này là bắt buộc trước khi bắt đầu can thiệp sâu vào các tác vụ như định nghĩa lại prompt hệ thống hay thay đổi quy trình xử lý của agent. Nếu file YAML xuất ra thiếu các định nghĩa cần thiết, đó là dấu hiệu rõ ràng rằng profile của bạn chưa được nạp đúng bundle, và việc xử lý lỗi sẽ trở nên tường minh hơn nhiều so với việc chỉ nhìn vào thông báo lỗi runtime.

## Giới hạn và rủi ro trong giai đoạn Preview

Mặc dù triết lý 'tất cả là plugin' mang lại sự linh hoạt đáng kinh ngạc cho việc thử nghiệm, nhưng điều quan trọng cần giữ cái đầu lạnh là DeepSeek Harness hiện vẫn chỉ đang trong giai đoạn Developer Preview. Điều này không chỉ là một dòng thông báo trên README, mà là một thực tế về tốc độ lặp lại của dự án. Mình đặc biệt lưu ý rằng các thay đổi gây phá vỡ tính tương thích (compatibility-breaking changes) xảy ra rất thường xuyên. Nếu bạn chọn dự án này cho một hệ thống agent cần sự ổn định dài hạn, bạn gần như chắc chắn sẽ đối mặt với các vấn đề về cấu hình plugin không còn hợp lệ sau mỗi đợt cập nhật.

Sự linh hoạt đi kèm với cái giá là sự phức tạp trong việc quản lý cấu hình theo lớp. Khác với các framework agent nguyên khối, nơi mọi thứ đều được đóng gói sẵn, tại đây bạn phải chấp nhận rằng mỗi thay đổi bạn thực hiện trên lớp trên cùng đều có thể ảnh hưởng đến cách Cordis vận hành toàn bộ hệ thống. Đối với những người mới tiếp cận, rào cản học tập để nắm vững các khái niệm về Cordis và cách thức các bundle tương tác với nhau là không hề nhỏ. Bạn không chỉ cần biết cách code, mà còn phải hiểu cách các dịch vụ và hiệu ứng được quản lý bên trong một bối cảnh (context) dùng chung.

Quyết định sử dụng công cụ này nên dựa trên nhu cầu tùy biến thực sự, thay vì chạy theo sự mới mẻ của kiến trúc. Nếu bài toán của bạn đơn giản, việc áp dụng DeepSeek Harness có thể là 'overkill' và gây khó khăn cho việc bảo trì. Hãy đảm bảo bạn đã dành thời gian đọc các tài liệu về kiến trúc và hiểu rõ các giới hạn về sự ổn định API trước khi cam kết triển khai bất kỳ thành phần nào lên môi trường mà bạn coi trọng.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Khởi chạy Web UI nhanh qua npx

**Đầu vào:** Node.js môi trường cục bộ

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Web UI khởi chạy tại 127.0.0.1:3080

**Kiểm tra:** Truy cập trình duyệt để xác nhận giao diện đã hiển thị

**Chuyển tiếp:** Đã sẵn sàng để khám phá các tính năng agent demo

### Bước 2: Kiểm tra cấu hình plugin hệ thống

**Đầu vào:** Đang ở trong thư mục dự án hoặc sử dụng npx

**Lệnh thực thi:**

```bash
dsh --profile web --dump-config
```

**Đầu ra mong đợi:** Hiển thị nội dung YAML mô tả cây plugin hiện tại

**Kiểm tra:** So sánh nội dung hiển thị với sơ đồ plugin dự kiến để đảm bảo thứ tự ưu tiên các layer

**Chuyển tiếp:** Hiểu rõ cấu trúc cây plugin hiện tại để tiến hành sửa đổi hoặc mở rộng

## Kết luận

DeepSeek Harness mở ra tiềm năng lớn cho những ai muốn tự tay thiết kế và tinh chỉnh luồng hoạt động của agent thông qua các plugin có thể lắp ghép. Tuy nhiên, sự linh hoạt này đi kèm với độ dốc học tập nhất định liên quan đến framework Cordis và rủi ro từ việc dự án vẫn đang trong giai đoạn phát triển tiền bản. Lời khuyên là hãy sử dụng nó để thử nghiệm và nghiên cứu, đảm bảo bạn hiểu rõ cấu trúc cây plugin qua lệnh --dump-config trước khi thực hiện bất kỳ thay đổi nào.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn Developer Preview với tần suất cập nhật cao.
- Khả năng xảy ra các thay đổi gây phá vỡ tính tương thích (breaking changes) là rất lớn.
- Yêu cầu nắm vững framework Cordis để tùy biến sâu thay vì chỉ sử dụng các cấu hình mặc định.
- Chưa có đánh giá hiệu năng độc lập hoặc các benchmark quy mô lớn từ cộng đồng ngoài tài liệu chính thức.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-31.

- [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-31.

- [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2026-12-31.
