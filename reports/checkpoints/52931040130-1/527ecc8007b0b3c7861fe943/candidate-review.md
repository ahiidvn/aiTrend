# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Làm quen với DeepSeek Harness: Kiến trúc Plugin và quy trình tùy chỉnh

Trong phát triển ứng dụng thông minh (agent), việc cân bằng giữa tính linh hoạt và quản lý cấu hình luôn là thử thách lớn. DeepSeek Harness (dsh) giải quyết vấn đề này bằng kiến trúc "mọi thứ là plugin" được vận hành trên framework Cordis. Thay vì sử dụng một nhân hệ thống cố định, dsh cho phép thay thế linh hoạt mọi thành phần từ bộ điều hợp model, nhật ký phiên cho đến vòng lặp agent. Bài viết này sẽ phân tích cơ chế vận hành của khung làm việc này và đề xuất quy trình thực hành cho lập trình viên khi muốn tùy biến sâu vào hệ thống mà vẫn giữ được sự ổn định.

## Hiểu về tư duy 'Everything is a Plugin'

Điểm khác biệt cốt lõi của DeepSeek Harness là sự thiếu vắng của một nhân hệ thống đặc quyền. Trong các khung làm việc truyền thống, các thành phần thường được đóng gói chặt chẽ bên trong lõi hệ thống. Ngược lại, dsh xem mọi thành phần từ model adapter cho đến công cụ registry đều là các plugin có khả năng cắm và chạy nhờ được vận hành trên framework Cordis.

Kiến trúc này được hiện thực hóa thông qua việc xếp chồng các lớp khi khởi động hệ thống. Mỗi cấu hình YAML hoặc patch file bạn cung cấp sẽ được hệ thống đọc và hợp nhất thành một cây plugin. Việc này mang lại khả năng tùy biến linh hoạt, cho phép lập trình viên thay thế các module hiện có bằng phiên bản riêng mà không cần sửa đổi mã nguồn gốc.

Sự đánh đổi ở đây nằm giữa khả năng tùy biến vô hạn của hệ thống plugin so với sự ổn định thấp của API hiện tại trong giai đoạn developer preview. Khi không có nhân đặc quyền, việc xác định nguồn gốc lỗi đòi hỏi lập trình viên phải nắm rõ thứ tự xếp chồng của các layer thay vì chỉ dựa vào các thông báo lỗi nguyên khối.

## Khởi chạy và thiết lập môi trường phát triển

Để bắt đầu làm việc với DeepSeek Harness, bạn có hai lựa chọn chính: chạy qua npx cho mục đích kiểm tra nhanh hoặc clone từ nguồn nếu cần tùy biến sâu. Nếu chỉ cần chạy giao diện Web UI, lệnh npx @deepseek-ai/dsh web là cách nhanh nhất để khởi tạo môi trường tại cổng mặc định mà không cần cấu hình phức tạp.

Khi cần tùy biến plugin, bạn nên clone repository và sử dụng pnpm để quản lý gói. Quá trình build từ nguồn giúp chuẩn bị các artifact cần thiết để bạn có thể thao tác với hệ thống. Cần lưu ý rằng dsh kiểm soát chặt chẽ các entrypoint. Bất kỳ cố gắng chạy ứng dụng Node.js nào vượt qua hệ thống dsh đều sẽ bị từ chối, do đó hãy luôn sử dụng lệnh quản lý thông qua CLI của dsh để đảm bảo các lớp cấu hình được tải đúng thứ tự.

Trong môi trường phát triển thực tế, việc nắm rõ cách thức các bundle và profile tương tác với nhau giúp tránh tình trạng xung đột cấu hình khi thử nghiệm các tính năng mới.

## Quy trình kiểm chứng cấu hình an toàn

Thay vì sửa đổi trực tiếp vào các file cấu hình và hy vọng hệ thống vận hành đúng ý, chúng ta nên tuân thủ quy trình kiểm chứng cấu hình thông qua lệnh --dump-config. Khi bạn tạo một plugin mới hoặc áp dụng một file patch, hệ thống sẽ xếp chồng các layer này lên trên nhau theo một thứ tự ưu tiên nhất định.

Sử dụng lệnh dsh --profile web --dump-config là cách duy nhất để in ra cây cấu hình hiện tại mà máy tính của bạn đang sử dụng. Thông qua đầu ra này, lập trình viên có thể quan sát thứ tự các layer được tải và xác nhận rằng plugin tùy chỉnh của mình đã được đặt ở vị trí mong muốn trong cấu trúc hệ thống. Đây là bước quan trọng để tránh xung đột giữa các plugin, đặc biệt là khi cấu hình của bạn có thể ghi đè lên các thiết lập mặc định của dsh.

Phương pháp này giúp loại bỏ phán đoán chủ quan, cung cấp cơ sở thực tế để xác minh xem các thay đổi có thực sự được áp dụng trước khi đưa vào các bước vận hành tiếp theo.

## Đánh giá giới hạn và phương án thay thế

DeepSeek Harness hiện đang trong giai đoạn developer preview, điều này đồng nghĩa với việc người dùng cần chuẩn bị tinh thần đối mặt với các thay đổi gây mất tương thích cấu trúc trong tương lai gần. Việc thiếu vắng một tài liệu API hoàn chỉnh cho các plugin tùy chỉnh cũng đặt ra thách thức lớn đối với các đội ngũ muốn đưa khung làm việc này vào môi trường production.

Khi gặp sự cố cấu hình không hiển thị như mong đợi, giải pháp an toàn là quay về cấu hình profile mặc định và kiểm tra lại file cordis.patch.yml. Tránh việc mở rộng quá nhiều lớp patch không cần thiết khi chưa nắm rõ cơ chế gỡ lỗi của từng layer trong hệ thống.

## Kết luận

DeepSeek Harness mang lại sự linh hoạt đáng kinh ngạc cho lập trình viên nhờ kiến trúc plugin hóa dựa trên Cordis. Tuy nhiên, đi kèm với đó là sự phức tạp trong việc quản lý thứ tự xếp chồng các layer cấu hình. Khi làm việc với dự án đang trong giai đoạn phát triển nhanh (developer preview), việc ưu tiên các bước kiểm chứng cấu hình bằng CLI là chìa khóa để tránh các lỗi không mong muốn. Hãy luôn coi mỗi thay đổi của bạn là một lớp bổ sung (layer) vào cây hệ thống và xác nhận nó trước khi triển khai rộng rãi.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn developer preview, khả năng tương thích của API có thể thay đổi bất ngờ.
- Chưa có đánh giá đối chiếu độc lập về hiệu năng thực tế của hệ thống trong môi trường sản xuất.
- Tài liệu chi tiết về API plugin tùy chỉnh đang trong quá trình hoàn thiện nhanh chóng.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-31.

- 2. [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-31.
