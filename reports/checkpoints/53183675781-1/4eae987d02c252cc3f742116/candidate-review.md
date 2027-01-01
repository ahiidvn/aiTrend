# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Tối ưu hóa token cho coding agent với Caveman: Cơ chế nén cục bộ và quy trình thực thi

Khi vận hành các coding agent phổ biến như Claude Code hay Cursor, lập trình viên thường đối mặt với một bài toán quen thuộc: lượng token tiêu thụ tăng vọt do các đoạn log dài, kết quả công cụ trùng lặp và việc thiếu cơ chế tái sử dụng ngữ cảnh. Điều này không chỉ làm chậm quá trình phản hồi mà còn đẩy chi phí API lên mức đáng kể trong các phiên làm việc dài ngày. Để giải quyết nút thắt này, dự án mã nguồn mở Caveman đề xuất một lớp trung gian chạy trên máy cục bộ, ứng dụng mô hình nén 3.6 MB để lọc bớt dữ liệu thừa trước khi gửi đến nhà cung cấp mô hình. Bài viết sẽ phân tích cơ chế hoạt động của công cụ này, cách thiết lập trên môi trường local và phương pháp kiểm chứng hiệu quả thực tế mà không làm mất đi tính toàn vẹn của mã nguồn.

## Cơ chế nén cục bộ và bài toán giảm tải token

Khi vận hành các coding agent phổ biến như Claude Code hay Codex trong các tác vụ lập trình thực tế, lượng token tiêu thụ thường tăng nhanh do các đoạn log dài và kết quả trả về từ công cụ chứa nhiều thông tin lặp lại. Để giải quyết bài toán này, công cụ Caveman tích hợp cơ chế nén cục bộ mang tên trim-2 nhằm lọc bỏ dữ liệu dư thừa trước khi chuyển đến mô hình ngôn ngữ lớn.

Mô hình cục bộ dung lượng 3.6 MB này sẽ đọc yêu cầu thực tế và chỉ giữ lại các dòng kết quả từ công cụ thực sự trả lời cho câu hỏi đặt ra, đồng thời chú thích rõ các phần đã được thu gọn. Nhờ cách vận hành này, hệ thống bảo đảm mã nguồn và các tệp tin cấu hình giữ nguyên độ chính xác trong khi tổng lượng token đầu vào giảm đi đáng kể. Các đánh giá thực tế cho thấy phương pháp tối ưu hóa này giúp tiết kiệm chi phí vận hành rõ rệt trên các bộ chuẩn như Terminal-Bench 4 mà không làm thay đổi logic giải quyết vấn đề của agent.

Bên cạnh đó, trong các tình huống xử lý mã nguồn phức tạp như khi đối mặt với vòng đời render của React, việc truyền một đối tượng nội tuyến làm thuộc tính thường khiến cơ chế so sánh nông nhận diện thành một tham chiếu hoàn toàn mới trên mỗi chu kỳ. Điều này kích hoạt các đợt vẽ lại giao diện không cần thiết và đẩy lượng token phân tích lên cao. Caveman hỗ trợ nhận diện các ngữ cảnh này và định hướng agent áp dụng các giải pháp tối ưu như useMemo để ghi nhớ tham chiếu, qua đó giữ cho cấu trúc phản hồi luôn súc tích và tuân thủ các quy tắc ngôn ngữ điều khiển nghiêm ngặt.

## Duy trì bộ nhớ đệm prompt cache để tiết kiệm chi phí

Bên cạnh việc thu gọn dữ liệu trên đường truyền, chi phí vận hành các coding agent còn bị ảnh hưởng lớn bởi khoảng thời gian agent tạm dừng để chờ lập trình viên phản hồi hoặc kiểm tra mã nguồn. Khi phiên làm việc với các công cụ như Claude Code bị ngắt quãng, nhà cung cấp mô hình thường quên ngữ cảnh, buộc hệ thống phải trả toàn bộ chi phí đọc lại từ đầu cho câu hỏi tiếp theo.

Để khắc phục hiện tượng này, mô-đun waste-fixes trong Caveman tự động gửi lại các yêu cầu tối giản với tham số `max_tokens` bằng không tới hạ tầng của Anthropic nhằm giữ cho bộ nhớ đệm prompt cache luôn ở trạng thái sẵn sàng trong các khoảng thời gian nghỉ.

Nhờ duy trì lớp đệm này trên cả hai phía mà không cần xử lý phức tạp, hệ thống tránh được tình trạng mất phí đọc lại toàn bộ ngữ cảnh, từ đó hạ giá thành tổng thể cho các phiên làm việc kéo dài mà vẫn bảo đảm độ chính xác của mã nguồn.

## Quy trình cài đặt và tích hợp tự động trên máy cục bộ

Khi bắt đầu triển khai hệ thống, việc đầu tiên cần chú ý là môi trường máy chủ cục bộ phải đáp ứng yêu cầu phiên bản Node.js từ 22.13 trở lên để gói dòng lệnh `@caveman-ai/cli` có thể khởi chạy một cách ổn định.

Người dùng có thể khởi chạy trực tiếp các agent phổ biến thông qua câu lệnh chuyên biệt như `caveman claude` hay chuyển đổi qua các công cụ như `codex`, `gemini`, `aider`, và `qwen` để hệ thống tự động nhận diện và thiết lập các liên kết cần thiết trên thiết bị mà không làm thay đổi luồng công việc cốt lõi của công cụ gốc.

Bên cạnh đó, dự án còn cung cấp sẵn một bộ sưu tập gồm tám khối thao tác sẵn sàng sử dụng như `json-peek`, `test-summary` và `grep-defs` nhằm xử lý nhanh các tác vụ kịch bản lặp đi lặp lại của agent.

Khi agent bắt đầu gõ một kịch bản đã nằm trong phạm vi hỗ trợ của các khối này, hệ thống sẽ tự động đưa ra chỉ dẫn ngắn gọn yêu cầu agent sử dụng khối sẵn có mà không hề chặn hay viết lại câu lệnh.

Thông qua việc kiểm tra cấu trúc cục bộ bằng lệnh `caveman-blocks scan`, các nhóm phát triển có thể xác định chính xác những đoạn mã kịch bản nào đang được agent tự động tạo lại nhiều lần trong tháng để tối ưu hóa quy trình làm việc.

## Cấu hình tùy chỉnh và kiểm soát tệp thiết lập

Mọi thay đổi cấu hình và mức độ tối ưu hóa đều được ghi nhận trực tiếp vào tệp thiết lập cục bộ nằm tại đĩa cứng của người dùng, giúp đảm bảo tính minh bạch và kiểm soát chặt chẽ trước khi áp dụng vào các phiên làm việc thực tế với coding agent. Việc cấu hình chuyên sâu giúp kỹ sư tối ưu hóa chi phí API thông qua tệp `~/.caveman/caveman.yaml`, nơi bạn có thể chủ động vô hiệu hóa từng lớp middleware riêng lẻ như `trim_level: off` hoặc `epoch_compact: off`, hoặc lựa chọn hồ sơ tiết kiệm cấu hình sẵn `savings_profile: standard`. Cơ chế này cho phép tùy chỉnh linh hoạt phù hợp với đặc thù dự án mà không ảnh hưởng đến logic của công cụ gốc.

Bên cạnh cấu hình thủ công, công cụ hỗ trợ khả năng vận hành song song nhiều kỹ thuật nén dữ liệu, điển hình là việc chạy đồng thời các phương thức nén cũ cùng định dạng `trim-2`. Hệ thống sẽ tự động đối chiếu và chọn ra phiên bản dữ liệu nhỏ nhất trước khi truyền qua giao thức WebSocket, từ đó giảm tối đa lưu lượng token không cần thiết. Ngoài ra, chế độ Auto thông minh cho phép hệ thống tự lựa chọn mô hình và mức độ nỗ lực phù hợp với độ phức tạp của từng tác vụ, chẳng hạn như tự động chọn Opus 5.5 khi gặp các bài toán lập trình chuyên sâu thay vì sử dụng các cấu hình cố định tốn kém.

Việc tích hợp còn mở rộng khả năng tối ưu hóa thông qua middleware ngay trong các khung làm việc phổ biến mà lập trình viên đã quen thuộc như Vercel AI SDK, LangChain, OpenAI hoặc trực tiếp thông qua các gọi hàm từ Anthropic. Khả năng tương thích này đảm bảo rằng quy trình nén token được áp dụng liền mạch trên hạ tầng hiện có, đồng thời người dùng có thể dễ dàng kiểm soát trạng thái các thành phần như đầu vào, đầu ra, các quy tắc định tuyến hoặc bản tóm tắt duyệt web thông qua các lệnh quản lý trạng thái tại terminal.

## Giới hạn, rủi ro bảo mật và quyền riêng tư dữ liệu

Khi vận hành các công cụ proxy cục bộ nhằm tối ưu hóa mã nguồn, vấn đề bảo mật thông tin và quyền riêng tư luôn là yếu tố cần được đặt lên hàng đầu. Với Caveman, toàn bộ dữ liệu nén và các văn bản script được xử lý trực tiếp trên thiết bị của người dùng. Tài liệu kỹ thuật xác nhận rằng văn bản script không bao giờ rời khỏi máy của bạn trong suốt quá trình kết nối và xử lý, giúp giảm thiểu rủi ro lộ lọt thông tin nhạy cảm ra môi trường bên ngoài.

Đối với các nội dung cần kiểm tra trực tuyến, công cụ tích hợp khả năng nén nội dung trang web thông qua Playwright, giúp giảm đáng kể lượng token cần gửi đến mô hình AI. Ví dụ, một bảng dữ liệu gồm 200 hàng có thể được thu gọn xuống chỉ còn 121 token, thay vì hơn 15.000 token nếu gửi toàn bộ nội dung thô, từ đó vừa giảm chi phí API vừa hạn chế việc chia sẻ dữ liệu thừa.

Tuy nhiên, để bảo đảm an toàn cho các tác vụ quan trọng, Caveman tuân thủ nguyên tắc xử lý có chọn lọc. Các cảnh báo bảo mật, các hành động không thể đảo ngược hoặc những trạng thái khi người dùng cảm thấy bối rối sẽ luôn được hệ thống giữ lại ở dạng đầy đủ, không bị cắt xén hay nén. Điều này đảm bảo rằng khi làm việc với Claude, agent vẫn nhận được đầy đủ các tín hiệu cảnh báo quan trọng để dừng lại đúng lúc, thay vì tự động thực thi các hành động rủi ro do thông tin bị lược bỏ quá mức.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Cài đặt CLI Caveman

**Đầu vào:** Mở terminal trên máy trạm có hỗ trợ Node.js 22.13+

**Lệnh thực thi:**

```bash
npx @caveman-ai/cli@latest
```

**Đầu ra mong đợi:** Công cụ tự động quét các agent được hỗ trợ trên máy và thiết lập hook tương ứng.

**Kiểm tra:** Kiểm tra danh sách agent đã được nhận diện thông qua giao diện dòng lệnh.

**Chuyển tiếp:** Chuyển sang bước kiểm tra trạng thái hoạt động của các thành phần middleware.

### Bước 2: Kiểm tra trạng thái cấu hình

**Đầu vào:** Terminal hệ thống

**Lệnh thực thi:**

```bash
caveman status
```

**Đầu ra mong đợi:** Hiển thị các thành phần đang bật, các agent được kết nối và bước tiếp theo.

**Kiểm tra:** Xác nhận các rock mong muốn đã được kích hoạt trong hệ thống.

**Chuyển tiếp:** Hoàn tất quá trình thiết lập và bắt đầu phiên làm việc với agent.

## Kết luận

Việc tối ưu hóa token không chỉ giúp giảm chi phí API mà còn cải thiện tốc độ phản hồi của các coding agent trong quá trình phát triển phần mềm. Thông qua việc sử dụng lớp middleware cục bộ như Caveman kết hợp với cơ chế trim-2 và duy trì prompt cache, lập trình viên có thể kiểm soát tốt hơn lượng dữ liệu truyền tải mà không làm suy giảm logic lập trình cốt lõi. Tuy nhiên, việc áp dụng cần đi kèm với việc theo dõi sát sao tệp cấu hình và các yêu cầu về phiên bản môi trường runtime để đảm bảo hệ thống vận hành ổn định.

## Giới hạn và lưu ý

- Công cụ yêu cầu môi trường Node.js phiên bản 22.13 trở lên để chạy CLI và tự động cấu hình hook.
- Các bản sao lưu khôi phục cục bộ được lưu dưới dạng văn bản thuần túy trong tệp ccr.db và cần được dọn dẹp thủ công khi cần.
- Hiệu quả tiết kiệm token có thể thay đổi tùy thuộc vào tính chất phức tạp của từng tác vụ lập trình thực tế.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [JuliusBrussee/caveman — Tài liệu dự án](<https://github.com/JuliusBrussee/caveman>) — truy cập 2027-01-01.

- 2. [caveman/SECURITY.md at main · JuliusBrussee/caveman](<https://github.com/JuliusBrussee/caveman/blob/main/SECURITY.md>) — truy cập 2027-01-01.
