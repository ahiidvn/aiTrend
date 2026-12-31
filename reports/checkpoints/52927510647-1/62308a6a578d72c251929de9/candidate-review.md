# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Học Generative AI từ nền tảng: Lộ trình 21 bài học và cách thiết lập môi trường phát triển chính xác

Khi bắt đầu tiếp cận với Trí tuệ nhân tạo tạo sinh, phần lớn người học thường rơi vào trạng thái ngợp trước các kho tài liệu rời rạc hoặc các hướng dẫn chung chung không có điểm tựa thực hành. Điều mình quan tâm là cách tiếp cận từ một chương trình chuẩn hóa thay vì tự mày mò từng mảnh ghép nhỏ. Khoá học mã nguồn mở từ Microsoft Cloud Advocates mang lại một bức tranh toàn diện với 21 bài học chia đều giữa lý thuyết và mã nguồn thực tế, nhưng việc triển khai không chỉ đơn thuần là tải toàn bộ kho lưu trữ về máy [0a41148a11d40ce6]. Vấn đề cốt lõi đặt ra cho người học không nằm ở việc đọc hiểu lý thuyết, mà là cách thiết lập môi trường phát triển cục bộ sao cho tối ưu và xử lý chính xác các yêu cầu phụ thuộc riêng biệt vốn thay đổi theo từng bài tập cụ thể.

## Cấu trúc 21 bài học: Phân biệt rõ giữa lý thuyết và mã nguồn thực hành

Khi tiếp cận kho tàng kiến thức về trí tuệ nhân tạo tạo sinh, việc phân loại rõ ràng cấu trúc tài liệu giúp người học không bị ngợp trước lượng thông tin lớn. Chương trình học từ Microsoft Cloud Advocates được thiết kế với tổng cộng 21 bài học, trong đó mỗi phần mang một mục đích tiếp cận riêng biệt [0a41148a11d40ce6]. Điều mình quan tâm là cách cấu trúc này tách biệt rạch ròi giữa nền tảng lý thuyết và mã nguồn thực tế, giúp người học định hình đúng tư duy trước khi bắt tay vào viết code.

Cụ thể, các bài học được chia thành hai nhóm chính gồm nhóm lý thuyết và nhóm thực hành xây dựng ứng dụng [0a41148a11d40ce6]. Nhóm bài học lý thuyết tập trung giải thích các khái niệm nền tảng của generative AI, trong khi nhóm thực hành cung cấp các ví dụ mã nguồn cụ thể bằng Python hoặc TypeScript [0a41148a11d40ce6]. Sự phân chia này giúp người học không bị nhầm lẫn giữa việc nắm bắt bản chất công nghệ và việc triển khai kỹ thuật cụ thể trong từng ngữ cảnh bài tập, từ đó xây dựng nền tảng vững chắc trước khi tiến tới các mô hình phức tạp hơn.

Việc xác định rõ ràng lộ trình này mang lại tính định hướng cao, cho phép người học chủ động chọn điểm xuất phát phù hợp với trình độ cá nhân mà không nhất thiết phải tuân theo thứ tự tuyến tính [0a41148a11d40ce6]. Dù bạn muốn tìm hiểu sâu về cơ chế hoạt động của mô hình hay trực tiếp thử nghiệm các đoạn mã xây dựng ứng dụng, tài liệu đều cung cấp các hướng dẫn tương ứng đi kèm với hệ thống tài nguyên hỗ trợ phong phú ở phần cuối mỗi bài học [0a41148a11d40ce6].

## Tối ưu hóa dung lượng lưu trữ cục bộ với Git Sparse Checkout

Việc tải toàn bộ mã nguồn của một dự án lớn chứa hơn năm mươi ngôn ngữ dịch thường gây lãng phí dung lượng lưu trữ cục bộ và kéo dài thời gian chờ đợi [0a41148a11d40ce6]. Để giải quyết bài toán này, khoá học cung cấp một giải pháp kỹ thuật tinh gọn thông qua lệnh sparse checkout của Git, giúp người dùng chỉ tải về những thành phần cốt lõi thực sự phục vụ cho quá trình học tập. Điều mình quan tâm ở đây là cách Git xử lý việc loại trừ thư mục giúp môi trường làm việc trở nên nhẹ nhàng hơn đáng kể so với việc tải toàn bộ cấu trúc dự án.

Thay vì sử dụng lệnh clone thông thường, người học trên môi trường Bash, macOS hoặc Linux có thể thiết lập bộ lọc để loại bỏ hoàn toàn các thư mục dịch thuật và hình ảnh không cần thiết ngay từ khâu khởi tạo [0a41148a11d40ce6]. Lệnh `git sparse-checkout set --no-cone ' /* ' ' !translations ' ' !translated_images '` là chìa khóa để thực hiện điều này sau khi đã khởi tạo repository với bộ lọc `blob:none` [0a41148a11d40ce6]. Thao tác này không chỉ giữ cho thư mục làm việc gọn gàng mà còn tối ưu hóa băng thông mạng, tạo ra điểm khởi đầu sạch sẽ trước khi bước vào các phần thiết lập môi trường lập trình tiếp theo.

Tuy nhiên, cần lưu ý rằng việc tối ưu hóa này chỉ giải quyết vấn đề dung lượng tải xuống ban đầu chứ không thay thế cho các yêu cầu cấu hình phụ thuộc cục bộ ở mỗi bài học. Dù bạn đã có một repo tinh gọn, khi thực hiện các bài tập thực hành 'Build', đặc biệt là những module nâng cao như bài 17, tài liệu lưu ý rằng bài học này yêu cầu các phụ thuộc riêng bao gồm dự án Microsoft Foundry cùng với tính năng đăng nhập Microsoft Entra ID, hoặc có thể sử dụng giải pháp thay thế là .NET 8 SDK hoặc phiên bản mới hơn [0a41148a11d40ce6]. Đây là điểm mà người học cần tuân thủ theo hướng dẫn riêng của từng bài học thay vì chỉ dựa vào thiết lập môi trường gốc của toàn bộ dự án [0a41148a11d40ce6]. Việc kiểm tra và xử lý phụ thuộc riêng lẻ cho từng module mới là yếu tố quyết định sự thành công khi chạy các script mẫu.

## Thiết lập môi trường phát triển và bài toán phụ thuộc cục bộ

Quá trình thiết lập môi trường phát triển đòi hỏi người học phải chuẩn bị đúng các phiên bản công cụ nền tảng thay vì chỉ cài đặt một cách ngẫu nhiên. Theo khuyến nghị từ tài liệu khóa học, Python 3.14.11 là phiên bản được khuyên dùng, trong đó Python 3.12 đóng vai trò là mức tối thiểu cần thiết để vận hành trơn tru các mã nguồn [0a41148a11d40ce6]. Bên cạnh đó, người học có thể linh hoạt lựa chọn các nhà cung cấp mô hình khác nhau tùy thuộc vào điều kiện thực tế của dự án. Cụ thể, bạn có thể sử dụng Azure OpenAI Service thông qua các bài tập được gán nhãn aoai-assignment, hoặc chọn OpenAI API với các bài tập oai-assignment [0a41148a11d40ce6]. Ngoài ra, nếu không muốn phụ thuộc vào các dịch vụ đám mây, tài liệu cung cấp tùy chọn Foundry Local cho phép chạy mô hình ngoại tuyến trên thiết bị cá nhân mà không cần đăng ký gói cước dịch vụ, dù điều này không thay thế cho các đánh giá bảo mật hoặc telemetry nội bộ [0a41148a11d40ce6].

Điều mình lưu ý ở đây là sự biệt lập trong cấu hình cho các bài thực hành nâng cao. Chẳng hạn, với bài học thứ 17 về xây dựng AI Agents, các thiết lập chung tại thư mục gốc của repository là không đủ. Bài học này yêu cầu người học phải thiết lập một dự án Microsoft Foundry riêng biệt và thực hiện xác thực thông qua Microsoft Entra ID [a42a942dfb1aceb7]. Đối với các nhà phát triển sử dụng nền tảng .NET, tài liệu cũng đề xuất sử dụng bộ SDK .NET 8 hoặc các phiên bản kế nhiệm như một giải pháp thay thế hiệu quả [a42a942dfb1aceb7]. Thay vì cố gắng áp dụng một cấu hình đồng nhất cho toàn bộ 21 bài học, việc kiểm tra kỹ file hướng dẫn cục bộ (README) bên trong từng thư mục bài học là cách duy nhất để tránh xung đột môi trường và đảm bảo mã nguồn chạy đúng với thiết kế của tác giả.

## Xử lý các ngoại lệ cấu hình nâng cao tại bài học đặc thù

Khi tiến hành các bài học nâng cao, đặc biệt là bài số 17 tập trung vào việc xây dựng các tác nhân trí tuệ nhân tạo, cấu hình mặc định của thư mục gốc sẽ không còn đủ đáp ứng [0a41148a11d40ce6]. Bài học này yêu cầu người học phải xử lý các phụ thuộc riêng biệt, bao gồm việc thiết lập một dự án Microsoft Foundry và thực hiện đăng nhập thông qua Microsoft Entra ID [0a41148a11d40ce6]. Đối với các nhà phát triển sử dụng hệ sinh thái .NET, tài liệu cung cấp một hướng đi song song bằng cách sử dụng .NET 8 SDK hoặc các phiên bản cao hơn làm phương án thay thế phù hợp [a42a942dfb1aceb7]. Điều này phản ánh một thực tế kỹ thuật quan trọng là các bài học chuyên sâu thường gắn liền với các dịch vụ và công cụ bên ngoài, đòi hỏi người học phải tuân thủ nghiêm ngặt các hướng dẫn cấu hình nằm sâu bên trong thư mục của từng bài thay vì chỉ dựa vào thiết lập khởi tạo ban đầu [0a41148a11d40ce6]. Việc bỏ qua các bước kiểm tra phụ thuộc đặc thù này chính là nguyên nhân phổ biến khiến mã nguồn thực thi trả về lỗi kết nối hoặc không thể xác thực với dịch vụ mô hình.

Để đảm bảo tính toàn vẹn của môi trường học tập, mình luôn khuyến nghị độc giả nên coi các tệp tin cấu hình cục bộ trong mỗi thư mục bài học là "luật bất biến" thay cho file README chung của toàn kho lưu trữ. Nếu bạn gặp lỗi khi khởi chạy script của bài 17, hãy tạm dừng việc kiểm tra lại biến môi trường toàn cục và tập trung vào các tệp phụ thuộc nằm ngay trong thư mục lesson-17. Việc này giúp tách biệt lỗi cấu hình môi trường chung với yêu cầu xác thực riêng biệt của dịch vụ Foundry hoặc Entra ID. Đối với người học mới, tiêu chí nghiệm thu đơn giản nhất là chạy thành công script mẫu và đối chiếu đầu ra với tệp mô tả dự kiến được cung cấp sẵn trong cùng thư mục bài học đó. Nếu các giá trị trả về khớp với tài liệu, bạn đã thiết lập đúng các tầng phụ thuộc phức tạp mà khóa học yêu cầu.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Tối ưu hóa repository trên môi trường Bash/macOS/Linux

**Đầu vào:** Đường dẫn terminal trống trên máy tính cá nhân

**Lệnh thực thi:**

```bash
git clone --filter=blob:none --sparse https://github.com/microsoft/generative-ai-for-beginners.git && cd generative-ai-for-beginners && git sparse-checkout set --no-cone ' /* ' ' !translations ' ' !translated_images '
```

**Đầu ra mong đợi:** Thư mục dự án được tải về cục bộ mà không bao gồm các tệp dịch ngôn ngữ và hình ảnh dịch.

**Kiểm tra:** Kiểm tra sự tồn tại của thư mục mã nguồn và xác nhận các thư mục translations đã được loại bỏ.

**Chuyển tiếp:** Chuyển sang bước kiểm tra phiên bản Python và thiết lập môi trường phát triển cục bộ.

## Kết luận

Việc tự học Generative AI đòi hỏi một chiến lược rõ ràng từ khâu chuẩn bị không gian lưu trữ cho đến việc tuân thủ các cấu hình cục bộ riêng biệt của từng bài tập. Thay vì dựa dẫm vào thiết lập chung của thư mục gốc, việc nắm vững các câu lệnh tinh chỉnh dung lượng và chủ động kiểm tra yêu cầu phụ thuộc của từng module sẽ giúp quá trình thực thi mã nguồn diễn ra suôn sẻ và đúng hướng [0a41148a11d40ce6].

## Giới hạn và lưu ý

- Các ví dụ mã nguồn có thể phụ thuộc vào phiên bản API bên thứ ba và cần được cập nhật theo thời gian.
- Lệnh git sparse-checkout yêu cầu phiên bản Git tương thích trên hệ thống của người dùng.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [microsoft/generative-ai-for-beginners — Tài liệu dự án](<https://github.com/microsoft/generative-ai-for-beginners>) — truy cập 2026-12-31.

- [generative-ai-for-beginners/translations/bn/README.md at main · microsoft/generative-ai-for-beginners](<https://github.com/microsoft/generative-ai-for-beginners/blob/main/translations/bn/README.md>) — truy cập 2026-12-31.
