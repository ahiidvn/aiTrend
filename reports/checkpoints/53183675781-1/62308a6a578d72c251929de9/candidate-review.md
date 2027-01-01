# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Bắt đầu với Generative AI: Lộ trình thực hành 21 bài học từ Microsoft

Khi bắt đầu xây dựng ứng dụng AI tạo sinh, sự choáng ngợp không chỉ đến từ độ phức tạp của mô hình mà còn là cấu trúc đồ sộ của các tài liệu học tập. Với lộ trình 21 bài từ Microsoft, điều mình quan tâm là cách thiết lập môi trường làm việc sao cho không gây xung đột và tiết kiệm thời gian khởi tạo. Thay vì chạy theo cấu hình mặc định toàn cục, việc tiếp cận theo module bài học giúp kiểm soát phụ thuộc tốt hơn. Theo tài liệu, các nội dung này được chia thành hai nhóm chính: nhóm bài học "Learn" tập trung giải thích các khái niệm cốt lõi, và nhóm bài học "Build" hướng dẫn triển khai ứng dụng thực tế thông qua các mẫu mã nguồn Python hoặc TypeScript tương ứng.

## Tối ưu dung lượng tải về với sparse checkout

Khi tải về các kho lưu trữ mã nguồn lớn trên GitHub, việc kéo toàn bộ tài nguyên bao gồm hàng chục thư mục dịch thuật ngôn ngữ khác nhau thường làm tăng dung lượng không cần thiết trên thiết bị cá nhân. Đối với người dùng làm việc trên môi trường Bash, macOS hoặc Linux, tài liệu dự án cung cấp phương pháp tải có chọn lọc để tối ưu hóa không gian lưu trữ cục bộ.

Để thực hiện điều này mà không phải tải xuống hơn 50 bản dịch ngôn ngữ, người học có thể áp dụng lệnh sparse checkout theo hướng dẫn chính thức từ kho lưu trữ. Cụ thể, bạn có thể khởi tạo bằng câu lệnh git clone kết hợp với cờ bộ lọc blob:none và sparse, sau đó thiết lập cấu hình loại trừ các thư mục không cần thiết.

Thao tác này giúp loại bỏ hoàn toàn các tệp ngôn ngữ và hình ảnh dịch thừa thãi trong quá trình đồng bộ mã nguồn. Kết quả là người học nhận được một thư mục làm việc gọn nhẹ, đủ điều kiện để bắt đầu các bài học thực hành mà không phải chờ đợi quá trình tải xuống kéo dài do dữ liệu ngoại vi.

Thực tế, việc áp dụng lệnh sparse checkout không chỉ tối ưu về dung lượng mà còn là cách để người học quản lý tài nguyên hệ thống một cách có chủ đích. Thay vì tải xuống hàng trăm megabyte dữ liệu thừa, việc giới hạn phạm vi tải về giúp môi trường phát triển của bạn tập trung hoàn toàn vào logic cốt lõi của khóa học. Cần lưu ý rằng việc sử dụng sparse checkout yêu cầu người dùng phải tự tay điều chỉnh cấu hình thư mục nếu trong tương lai bạn có nhu cầu làm việc với các tài liệu đã dịch. Nếu bạn thực hiện sai lệnh trong quá trình thiết lập, Git có thể báo lỗi về cấu hình sparse-checkout không hợp lệ; lúc này, cách kiểm chứng tốt nhất là kiểm tra lại nội dung thư mục `translations` xem đã thực sự trống hoặc bị loại trừ đúng cách chưa bằng lệnh `git sparse-checkout list` trước khi bắt đầu cài đặt các phụ thuộc khác.

## Phân loại mục tiêu học tập: Learn vs Build

Lộ trình 21 bài học được thiết kế nhằm phân chia rõ ràng giữa việc tiếp thu nền tảng lý thuyết và việc triển khai mã nguồn thực tế. Theo tài liệu khóa học, các nội dung được phân định rạch ròi để người học dễ dàng định hình mục tiêu nghiên cứu của mình.

Cấu trúc này chia nội dung thành hai dạng chính: các bài "Learn" cung cấp tư duy nền tảng, còn các bài "Build" cung cấp ví dụ thực hành bằng mã nguồn. Thông qua cách phân chia này, người học có thể linh hoạt bắt đầu từ việc tìm hiểu các khái niệm về quản lý vòng đời LLM (LLM Lifecycle), LLMOps, cho đến việc xây dựng ứng dụng Retrieval Augmented Generation (RAG) sử dụng vector databases, khai thác các mô hình nguồn mở qua Hugging Face, hay tích hợp Microsoft Agent Framework để phát triển tác nhân AI.

Việc phân loại rõ ràng giúp người học tránh sự chồng chéo trong quá trình thực hành, đặc biệt khi chuyển đổi giữa các môi trường lập trình khác nhau. Bạn nên bắt đầu với các bài 'Learn' để xây dựng nền tảng tư duy trước khi áp dụng mã nguồn trong các dự án 'Build'. Phương pháp này giúp củng cố khả năng nắm bắt logic của các khung làm việc như RAG hoặc việc tích hợp tác nhân AI một cách hệ thống thay vì thử nghiệm mã nguồn một cách rời rạc mà thiếu hiểu biết về cấu trúc nền tảng.

## Lựa chọn Provider mô hình phù hợp

Việc lựa chọn nhà cung cấp mô hình phù hợp đóng vai trò quyết định đến cách bạn triển khai mã nguồn trong suốt khóa học. Tùy thuộc vào ngân sách và hạ tầng phần cứng hiện có, tài liệu cung cấp nhiều phương án linh hoạt để người học kết nối mà không bị bó buộc vào một hệ sinh thái duy nhất.

Theo tài liệu khóa học, người học có thể chọn giữa Azure OpenAI Service, Microsoft Foundry, OpenAI API hoặc chạy mô hình cục bộ. Các tùy chọn cụ thể được phân bổ theo từng nhóm bài học như Azure OpenAI Service cho các bài học aoai-assignment, OpenAI API cho các bài học oai-assignment, hoặc sử dụng Microsoft Foundry Models có các mẫu kèm tiền tố tên tệp githubmodels.

Bên cạnh các dịch vụ đám mây, giải pháp Foundry Local cho phép bạn chạy mô hình hoàn toàn ngoại tuyến trên thiết bị của mình mà không cần bất kỳ gói đăng ký đám mây nào. Điều này giúp tối ưu hóa quá trình thử nghiệm khi kết nối mạng bị hạn chế hoặc khi bạn muốn kiểm soát dữ liệu cục bộ một cách tuyệt đối trước khi mở rộng quy mô triển khai.

Lựa chọn provider mô hình không chỉ ảnh hưởng đến chi phí vận hành mà còn thay đổi cách bạn kiểm chứng kết quả đầu ra của ứng dụng. Đối với người dùng mới, sử dụng Foundry Local mang lại lợi thế về kiểm soát dữ liệu hoàn toàn ngoại tuyến, phù hợp cho việc phát triển các nguyên mẫu ban đầu trước khi cân nhắc chuyển sang các API trả phí. Tuy nhiên, cần lưu ý rằng mỗi tùy chọn đều đòi hỏi việc cấu hình khóa xác thực và biến môi trường khác nhau; do đó, hãy xác minh log terminal sau mỗi lần kết nối để đảm bảo tính xác thực của provider trước khi thực hiện các truy vấn phức tạp.

## Thiết lập môi trường và phụ thuộc theo bài học

Bên cạnh việc chọn nhà cung cấp mô hình, thiết lập môi trường thực thi đòi hỏi sự chú ý kỹ lưỡng đến phiên bản ngôn ngữ và các phụ thuộc đặc thù của từng bài học. Việc cấu hình sai phiên bản Python có thể dẫn đến lỗi không mong muốn khi chạy các mã nguồn mẫu.

Khóa học đưa ra khuyến nghị cụ thể về môi trường: "The course recommends Python 3.14.11 , with Python 3.12 as the minimum." Do đó, việc kiểm tra kỹ phiên bản Python đang cài đặt trên máy tính là bước chuẩn bị không thể thiếu trước khi bắt đầu.

Đối với các bài học nâng cao, cấu hình chung ở thư mục gốc là chưa đủ. Đơn cử như trường hợp bài học 17, tài liệu chỉ rõ rằng đây là module yêu cầu các thiết lập phụ thuộc chuyên biệt bao gồm dự án Microsoft Foundry và đăng nhập Microsoft Entra ID. Người dùng có thể sử dụng .NET 10 SDK hoặc mới hơn như một phương án thay thế. Người học được khuyến cáo nên tuân thủ sát sao các chỉ dẫn cài đặt môi trường và quản lý phụ thuộc trong tệp README cục bộ của từng bài tập thay vì áp dụng duy nhất cấu hình ở thư mục gốc.

Một trong những rủi ro thường gặp khi thiết lập môi trường là xung đột phiên bản thư viện giữa các bài học có yêu cầu kỹ thuật đặc thù, đặc biệt với các bài tập yêu cầu xác thực như bài 17. Để kiểm chứng tính ổn định, hãy sử dụng các môi trường ảo (virtual environments) riêng biệt cho từng bài học thay vì cài đặt mọi phụ thuộc vào môi trường gốc. Việc này không chỉ giúp quản lý các cấu hình như Microsoft Entra ID hoặc bộ SDK .NET mà còn cho phép cô lập lỗi phát sinh, giúp quá trình gỡ lỗi trở nên khả thi hơn khi script không phản hồi đúng như kỳ vọng.

## Bước thực hành minh họa

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Tải repository bằng sparse checkout

**Đầu vào:** Lệnh git clone dành cho Bash/macOS/Linux

**Lệnh thực thi:**

```bash
git clone --filter=blob:none --sparse https://github.com/microsoft/generative-ai-for-beginners.git && cd generative-ai-for-beginners && git sparse-checkout set --no-cone ' /* ' ' !translations ' ' !translated_images '
```

**Đầu ra mong đợi:** Repository được tải về với dung lượng tối ưu, loại bỏ các thư mục translations và translated\_images.

**Kiểm tra:** Kiểm tra cấu trúc thư mục đảm bảo đã loại bỏ các folder dịch thuật.

**Chuyển tiếp:** Tiến hành cài đặt Python 3.12+ theo hướng dẫn riêng của từng bài học.

## Kết luận

Việc học Generative AI không nhất thiết phải là một quá trình cài đặt cồng kềnh. Bằng cách ưu tiên thực hiện sparse checkout và tuân thủ chặt chẽ README riêng của từng bài học, bạn sẽ tránh được phần lớn các lỗi môi trường phổ biến. Theo tài liệu, "The course recommends Python 3.14.11, with Python 3.12 as the minimum," do đó hãy luôn kiểm tra phiên bản cục bộ của mình trước khi bắt đầu bài học thực hành để đảm bảo quá trình nghiệm thu script diễn ra suôn sẻ.

## Giới hạn và lưu ý

- Bài viết không cung cấp hướng dẫn cài đặt chi tiết cho tất cả các hệ điều hành ngoại trừ Bash/macOS/Linux.
- Khả năng tương thích của mã nguồn với các phiên bản Python cao hơn 3.14.11 chưa được xác nhận.
- Người học phải tự quản lý các phụ thuộc môi trường riêng lẻ vì mỗi bài học có cấu hình đặc thù.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [microsoft/generative-ai-for-beginners — Tài liệu dự án](<https://github.com/microsoft/generative-ai-for-beginners>) — truy cập 2027-01-01.
