# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Tư duy phòng thủ: Bài học từ Niels Provos về bảo mật AI và mã nguồn cũ

Trong bảo mật, sự tự mãn là rủi ro lớn nhất. Niels Provos, đồng tác giả của bcrypt, từng đối mặt với thực tế rằng chính mình đã vô tình đưa lỗ hổng vào mã nguồn OpenBSD từ năm 1998, một sai lầm chỉ được phát hiện sau gần ba thập kỷ. Điều này đặt ra dấu hỏi lớn cho kỷ nguyên AI: nếu mã nguồn quan trọng còn có thể 'ẩn mình' lâu đến vậy, liệu các AI agent với quyền truy cập rộng rãi có đang mở ra những cánh cửa rủi ro mà chúng ta chưa từng hình dung?

## Cái bẫy của 'Mã nguồn an toàn'

Điều mình luôn trăn trở trong phát triển phần mềm chính là sự tự mãn đối với những dòng code đã vận hành ổn định qua nhiều năm. Chúng ta thường có tâm lý mặc định rằng mã nguồn cũ là an toàn, đơn giản vì nó đã vượt qua thử thách của thời gian. Tuy nhiên, thực tế từ OpenBSD đã cho thấy một góc nhìn nghiệt ngã hơn. Niels Provos từng phát hiện chính mình đã vô tình đưa một lỗ hổng vào hệ điều hành này từ năm 1998, và nó cứ nằm đó suốt 27 năm mà không ai hay biết.

Nhìn nhận về sự cố này, thực tế đáng kinh ngạc là ngay cả những tác giả trực tiếp viết ra hệ thống cũng có thể bỏ quên các điểm yếu tiềm ẩn trong thời gian dài. Lỗ hổng này không tự nhiên biến mất hay trở nên vô hại theo thời gian. Ngược lại, nó giống như một quả bom nổ chậm chờ đợi người tìm ra cách khai thác. Khi đối mặt với các thành phần cũ trong dự án, mình cho rằng thay vì tin tưởng mù quáng, chúng ta cần chủ động thực hiện kiểm soát lại các thành phần cốt lõi. Cũ không đồng nghĩa với an toàn, và sự ổn định mà bạn quan sát được chỉ là trạng thái chưa bị khai thác chứ không phải bằng chứng cho sự bảo mật tuyệt đối.

Việc xem xét lại mã nguồn cũ đòi hỏi một phương pháp kiểm tra thực tế dựa trên các công cụ rà soát hiện đại. Khi các mô hình phân tích tiên tiến được áp dụng vào các dự án lâu năm, chúng có thể bóc tách các tầng logic phức tạp mà con người đã bỏ quên trong nhiều thập kỷ. Để kiểm chứng tính toàn vẹn của mã nguồn, các kỹ sư cần chủ động lập danh mục các đoạn code cốt lõi chưa từng được cập nhật và chạy quét tự động bằng các công cụ kiểm tra bảo mật mới nhất nhằm phát hiện sớm các điểm yếu tiềm ẩn trước khi chúng bị khai thác ngoài thực tế.

## Honeypot trong thời đại AI: Từ bẫy server đến bẫy suy luận

Khái niệm honeypot vốn dĩ rất quen thuộc trong bảo mật mạng truyền thống, nhưng mình nhận thấy nó đang mang một ý nghĩa mới mẻ khi đặt vào ngữ cảnh AI. Các hệ thống bẫy kỹ thuật số được thiết kế với giả định rằng không có người dùng thật sự nào nên tiếp cận chúng, từ đó giúp người vận hành ghi nhận toàn bộ các thao tác thăm dò từ bên ngoài.

Trong kỷ nguyên AI, mình quan tâm đến cách áp dụng ý tưởng này để tạo ra các nội dung bẫy mang tính suy luận. Bạn có thể thiết lập các trang nội dung giả định với các đoạn prompt injection hấp dẫn để quan sát xem AI agent của mình hoặc bot bên ngoài sẽ phản ứng thế nào. Khi một tác nhân tương tác với dữ liệu mà không có người dùng chân chính nào nên truy cập, hệ thống lập tức nhận được tín hiệu cảnh báo sớm. Thay vì cố gắng chặn mọi đầu vào, việc tạo ra môi trường quan sát cho phép chúng ta chủ động theo dõi cách AI xử lý các tình huống bất thường thay vì để chúng tự vận hành trong không gian kín.

Việc mở rộng cách tiếp cận này sang môi trường agent giúp chúng ta hiểu rõ hơn về các điểm mù trong quá trình tự động hóa. Khi bot hoặc agent tự trị dò tìm các liên kết ẩn, cách chúng phản hồi lại các chỉ dẫn cài cắm sẵn sẽ bộc lộ ý đồ thao túng hoặc khả năng bị dẫn dắt bởi dữ liệu bên ngoài. Thay vì phỏng đoán độ an toàn của hệ thống qua tài liệu lý thuyết, việc dựng lên các không gian bẫy kiểm soát giúp tạo ra dữ liệu thực tế về hành vi của agent trước khi cấp cho chúng các quyền hạn sâu hơn vào hệ thống hạ tầng.

## Chuyển dịch sang chính sách xác định (Deterministic Policies)

Điều mình luôn trăn trở trong việc triển khai AI agent là sự phụ thuộc quá mức vào khả năng suy luận tự thân của LLM để đảm bảo an toàn. Niels Provos đã chỉ ra một rủi ro cốt lõi khi chúng ta trao cho agent toàn bộ đặc quyền: một hệ thống không thể dự đoán được các phán đoán của chính nó sẽ rất khó kiểm soát khi gặp tình huống lạ. "He sees AI agents being handed broad access and wants deterministic policies a human can review." Thay vì phó mặc cho mô hình tự quyết định xem hành động nào là hợp lệ, việc thiết lập các chính sách xác định (deterministic policies) trở thành rào cản cần thiết.

Việc chuyển dịch này có nghĩa là bạn cần một bản hiến pháp (constitution) bằng ngôn ngữ tự nhiên, sau đó chuyển đổi nó thành các quy tắc thực thi cứng nhắc. Điểm hay của cách tiếp cận này là nó cho phép con người kiểm duyệt chính xác agent được phép làm gì trước khi bất kỳ yêu cầu nào được thực thi. Điều này giúp loại bỏ sự không chắc chắn khi dùng LLM làm "chốt chặn" bảo mật cuối cùng, vốn dĩ bản chất của nó là xác suất. Bằng cách thiết lập các chính sách có thể kiểm tra thủ công, bạn đang tạo ra một lớp bảo vệ hữu hình, nơi ranh giới hành động được định nghĩa rõ ràng thay vì để agent tự "đoán" quyền hạn của mình trong mỗi ngữ cảnh khác nhau.

## Checklist nghiệm thu: Kiểm soát quyền hạn AI

Để nghiệm thu quyền hạn của một AI agent, mình đề xuất một checklist đơn giản nhưng thực tế để tránh việc cấp quyền quá mức. Đầu tiên, hãy liệt kê danh sách mọi API hoặc tệp tin mà agent có khả năng truy cập, thay vì giả định rằng hệ thống phân quyền của môi trường chứa agent là đủ. Sau đó, hãy xây dựng một hiến pháp quy định hành vi bằng ngôn ngữ tự nhiên. Nếu bạn đang thiết lập một agent có quyền truy cập API, hãy mô tả quy tắc hoạt động cụ thể và đối chiếu nó với cách agent phản hồi khi gặp các input lạ hoặc dữ liệu không mong đợi.

Một cách hiệu quả để kiểm tra là thiết lập các nội dung bẫy ngay trong tầm truy cập của agent. Như Niels Provos đã chia sẻ về cách ông tạo ra các bẫy kiểm tra, "I basically created a website with compelling-looking articles and lots of different prompt injections." Bằng cách đặt các trang nội dung này, bạn có thể quan sát xem agent có bị sa đà vào việc quét hoặc xử lý các yêu cầu không nằm trong mục đích ban đầu hay không. Nếu agent bắt đầu tương tác với các thành phần bẫy hoặc cố gắng vượt quá các chính sách đã xác định, đó chính là tín hiệu cho thấy chính sách của bạn cần được siết chặt lại. Việc chủ động tạo ra các tình huống hình dung những điều có thể sai giúp bạn hiểu rõ giới hạn thực sự của hệ thống trước khi triển khai thực tế.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Kiểm kê quyền hạn Agent

**Đầu vào:** Danh sách các quyền truy cập API mà AI agent hiện đang nắm giữ.

**Thao tác:** Liệt kê chi tiết mọi quyền ghi, đọc, xóa, hoặc thực thi mà agent có khả năng thực hiện trên môi trường production.

**Đầu ra mong đợi:** Một bảng tổng hợp quyền hạn để thực hiện bước đối chiếu thủ công.

**Kiểm tra:** So sánh danh sách này với yêu cầu công việc tối thiểu của agent để loại bỏ các quyền thừa.

**Chuyển tiếp:** Dùng kết quả này để viết chính sách xác định (constitution).

## Kết luận

Bảo mật không phải là đích đến, mà là một cuộc chạy đua không hồi kết. Việc hình dung ra những kịch bản xấu nhất—như cách Niels Provos đã làm suốt sự nghiệp của mình—là chìa khóa để xây dựng các hệ thống bền vững. Thay vì phó mặc quyền an ninh cho các thuật toán AI tự vận hành, hãy tập trung vào các chính sách xác định, minh bạch và có thể can thiệp được.

## Giới hạn và lưu ý

- Bài viết không cung cấp các công cụ honeypot sẵn dùng để triển khai ngay lập tức.
- Các chính sách xác định cho AI agent mang tính tư duy chiến lược, cần tùy chỉnh theo kiến trúc hệ thống riêng biệt của từng doanh nghiệp.
- Thông tin về các mô hình AI cụ thể như Mythos chỉ mang tính chất minh họa về khả năng phát hiện lỗi, không phải hướng dẫn sử dụng công cụ đó.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [Niels Provos on bcrypt, honeypots, AI agents, and imagining how things go wrong](<https://blog.github.com/security/niels-provos-on-bcrypt-honeypots-ai-agents-and-imagining-how-things-go-wrong/>) — truy cập 2026-12-30.
