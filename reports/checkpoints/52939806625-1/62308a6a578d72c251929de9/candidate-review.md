# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Bắt đầu với khóa học Generative AI: Lộ trình và thiết lập tối ưu

Việc tiếp cận Generative AI thông qua khóa học chính thức của Microsoft Cloud Advocates không chỉ dừng lại ở việc đọc tài liệu. Với cấu trúc gồm 21 bài học, người học cần sự chủ động trong việc thiết lập môi trường thay vì chỉ đơn thuần clone toàn bộ kho dữ liệu. Điều mình quan tâm là làm sao để tối ưu hóa tài nguyên phần cứng ngay từ bước bắt đầu, tránh các lỗi phụ thuộc phát sinh khi làm việc với các framework khác nhau.

## Tối ưu hóa dung lượng với Sparse Checkout

Việc clone toàn bộ repository chứa hơn 50 ngôn ngữ dịch thuật không chỉ tiêu tốn băng thông mà còn làm nặng thêm không gian đĩa trên máy tính cá nhân. Để tối ưu hóa quá trình này, bạn hoàn toàn có thể sử dụng kỹ thuật sparse checkout. Phương pháp này cho phép Git chỉ tải xuống những thư mục cần thiết, loại bỏ hoàn toàn các tệp ngôn ngữ và hình ảnh dịch thuật vốn không phục vụ trực tiếp cho việc thực hành code.

Nếu bạn đang sử dụng hệ điều hành Bash, macOS hoặc Linux, hãy thực hiện lần lượt các lệnh sau để khởi tạo kho lưu trữ với tùy chọn bộ lọc hiệu quả:

```bash
git clone --filter=blob:none --sparse https://github.com/microsoft/generative-ai-for-beginners.git
cd generative-ai-for-beginners
git sparse-checkout set --no-cone ' /* ' ' !translations ' ' !translated_images '
```

Đối với người dùng Windows sử dụng môi trường CMD, cú pháp tương tự được áp dụng để đạt được kết quả tương đương mà không phải gánh thêm dung lượng thừa:

```cmd
git clone --filter=blob:none --sparse https://github.com/microsoft/generative-ai-for-beginners.git
cd generative-ai-for-beginners
git sparse-checkout set --no-cone " /* " " !translations" "! translated_images "
```

Việc thực hiện sparse checkout ngay từ đầu giúp bạn tiết kiệm thời gian đáng kể, đồng thời giữ cho cấu trúc thư mục làm việc của mình gọn gàng. Đây là bước chuẩn bị kỹ thuật quan trọng giúp bạn tập trung hoàn toàn vào nội dung 21 bài học thay vì phải quản lý các tệp tin thừa không liên quan.

## Lựa chọn phương thức thực thi mô hình

Khi bắt đầu thực thi các đoạn mã trong khóa học, việc lựa chọn phương thức cung cấp mô hình đóng vai trò then chốt trong việc quản lý chi phí và hạ tầng. Khóa học hỗ trợ sự linh hoạt tối đa cho người học, từ việc tận dụng hạ tầng cloud cho đến việc chạy mô hình hoàn toàn cục bộ trên thiết bị cá nhân.

Người học có thể cân nhắc giữa bốn phương thức chính tùy thuộc vào điều kiện hiện có: Azure OpenAI Service (đối với các lesson có chỉ định "aoai-assignment"), các mô hình Microsoft Foundry, sử dụng trực tiếp OpenAI API (cho lesson "oai-assignment"), hoặc chạy Local thông qua Foundry Local để không cần đăng ký tài khoản cloud. Lưu ý rằng việc sử dụng Microsoft Foundry yêu cầu các tệp mẫu chứa tiền tố "githubmodels" để đảm bảo tính tương thích. 

Điều mình luôn nhắc nhở độc giả là cần chuẩn bị sẵn một tài khoản GitHub để fork repository về không gian lưu trữ cá nhân trước khi bắt đầu. Việc này không chỉ giúp bạn quản lý các thay đổi mã nguồn của riêng mình mà còn là bước xác thực cơ bản nhất. Đối với những bạn ưu tiên sự riêng tư và không muốn phụ thuộc vào chi phí API, lựa chọn Foundry Local là giải pháp tối ưu, cho phép chạy mô hình ngay trên máy tính mà không cần bất kỳ gói subscription cloud nào, miễn là thiết bị của bạn đáp ứng được các yêu cầu phần cứng tối thiểu.

## Thiết lập môi trường ảo và phiên bản Python

Việc lựa chọn phiên bản Python phù hợp đóng vai trò quyết định đến tính ổn định khi thực thi các đoạn mã thực hành trong khóa học. Khóa học đưa ra khuyến nghị cụ thể về môi trường vận hành, trong đó Python 3.14.11 là phiên bản được khuyên dùng tối ưu, đồng thời ấn định Python 3.12 là mức tối thiểu cần đáp ứng để tránh các lỗi xung đột cú pháp hoặc thiếu hụt tính năng thư viện.

Việc sử dụng chung một môi trường Python duy nhất tại thư mục gốc cho toàn bộ 21 bài học rất dễ dẫn đến tình trạng quá tải hoặc xung đột gói phụ thuộc giữa các bài Learn và Build. Do đó, người học nên chủ động thiết lập các môi trường ảo (virtual environment) riêng biệt cho từng bài thực hành, đồng thời kiểm tra kỹ phiên bản hiện tại thông qua lệnh hệ thống trước khi cài đặt các gói thư viện bổ sung.

Việc sử dụng các môi trường ảo chuyên biệt giúp cô lập các thư viện dependency, đảm bảo rằng mã nguồn của từng bài học không bị xung đột bởi các phiên bản package khác nhau trong cùng một dự án. Điều này đặc biệt quan trọng khi làm việc với các mô hình AI có yêu cầu khắt khe về phiên bản thư viện hoặc khi bạn chuyển đổi giữa các module 'Learn' và 'Build'. Bạn nên kiểm chứng cấu hình môi trường bằng cách tạo một tệp requirements.txt riêng cho từng bài học và kích hoạt môi trường ảo thông qua lệnh python -m venv .venv ngay tại thư mục lesson đó. Một kịch bản kiểm chứng đơn giản là chạy script khởi tạo model trong bài học; nếu terminal xuất hiện lỗi module không tồn tại, đó là dấu hiệu bạn đang sử dụng môi trường mặc định của hệ thống thay vì môi trường ảo đã được cấu hình riêng. Nếu cần thực hiện Fine-tuning hoặc chạy các tác vụ liên quan đến LLMOps, việc cô lập môi trường này còn hỗ trợ đáng kể trong việc gỡ lỗi các dependency xung đột vốn thường xuyên phát sinh khi cập nhật các thư viện bổ trợ từ Hugging Face hoặc các SDK của bên thứ ba.

## Xử lý các bài học phức tạp: Trường hợp Lesson 17

Khi tiến hành thực hiện các bài học nâng cao, Bài học 17 đòi hỏi một cơ chế thiết lập phức tạp hơn đáng kể so với các bài học cơ sở ban đầu. Cụ thể, bài học này yêu cầu người học phải chuẩn bị các phụ thuộc đặc thù bao gồm việc tích hợp một dự án Microsoft Foundry và thiết lập quy trình xác thực thông qua Microsoft Entra ID [1](<https://github.com/microsoft/generative-ai-for-beginners>).

Trong trường hợp không sử dụng Microsoft Entra ID, tài liệu cung cấp giải pháp thay thế là sử dụng bộ công cụ .NET 10 SDK hoặc phiên bản tương đương được chỉ định trong hướng dẫn riêng của bài [1](<https://github.com/microsoft/generative-ai-for-beginners>). Điều này đòi hỏi người học phải tuân thủ chặt chẽ các bước cấu hình cục bộ của riêng Lesson 17 thay vì chỉ dựa vào thiết lập tổng thể tại thư mục gốc của kho lưu trữ [1](<https://github.com/microsoft/generative-ai-for-beginners>).

Một thách thức phổ biến mà người học gặp phải là sự không đồng bộ giữa hướng dẫn cấu hình tổng thể và yêu cầu thực tế của Lesson 17, vốn đòi hỏi sự can thiệp thủ công vào các tệp tin cục bộ. Việc thiếu hụt Microsoft Entra ID không phải là ngõ cụt kỹ thuật nếu bạn sẵn sàng triển khai bộ công cụ .NET tương đương, tuy nhiên, quá trình này đòi hỏi kiến thức về quản lý SDK thay vì chỉ dùng các thư viện Python cơ bản. Một rủi ro tiềm ẩn là khi phiên bản .NET SDK trên máy cục bộ không khớp với cấu hình được chỉ định trong bài học, dẫn đến lỗi biên dịch trong quá trình tích hợp Foundry Agent Service. Để kiểm chứng tính ổn định của cấu hình này, bạn nên thực hiện lệnh kiểm tra phiên bản SDK ngay trước khi chạy tệp thực thi chính của bài học. Nếu quy trình xác thực thất bại, người học nên kiểm tra kỹ các biến môi trường được định nghĩa trong file `README` riêng của bài học thay vì cố gắng cài lại toàn bộ kho lưu trữ, vì các cấu hình chuyên biệt này thường ghi đè hoặc bổ sung trực tiếp vào thiết lập gốc của dự án.

## Quy trình nghiệm thu học tập

Quá trình nghiệm thu học tập yêu cầu người học không chỉ chạy mã thành công mà còn phải quản lý được các chỉ số hiệu năng trong vòng đời ứng dụng. Đối với các bài học thực hành, tài liệu nhấn mạnh vào việc sử dụng khung RAG (Retrieval Augmented Generation) để truy xuất embeddings từ cơ sở dữ liệu vector [1](<https://github.com/microsoft/generative-ai-for-beginners>). Người học cần nắm vững cách tích hợp các mô hình mã nguồn mở thông qua Hugging Face để làm chủ quá trình triển khai ứng dụng thực tế [1](<https://github.com/microsoft/generative-ai-for-beginners>). Việc hiểu sâu về LLM Lifecycle và các số đo cần thiết trong LLMOps sẽ giúp bạn đánh giá được chất lượng đầu ra của các ứng dụng AI tạo sinh một cách có hệ thống [1](<https://github.com/microsoft/generative-ai-for-beginners>).

Trong các bài học chuyên sâu hơn, việc xây dựng các AI agent đòi hỏi sự phối hợp chặt chẽ giữa Microsoft Agent Framework và Foundry Agent Service để vận hành các tác vụ tự động [1](<https://github.com/microsoft/generative-ai-for-beginners>). Điều này còn đi kèm với kiến thức nền tảng về fine-tuning, nơi người học sẽ khám phá lý do và cách thức tối ưu hóa mô hình ngôn ngữ lớn (LLMs) cũng như các mô hình ngôn ngữ nhỏ (SLMs) cho các mục đích cụ thể [1](<https://github.com/microsoft/generative-ai-for-beginners>). Thay vì kỳ vọng mọi bài học đều có cấu trúc môi trường giống hệt nhau, người học nên kiểm tra kỹ tệp README riêng của từng bài để tránh lỗi thiếu hụt các thư viện phụ thuộc đặc thù, vốn là nguyên nhân phổ biến dẫn đến thất bại khi nghiệm thu các bài Build phức tạp.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Clone repository bằng Sparse Checkout

**Đầu vào:** Terminal (Linux/macOS/Bash)

**Lệnh thực thi:**

```bash
git clone --filter=blob:none --sparse https://github.com/microsoft/generative-ai-for-beginners.git && cd generative-ai-for-beginners && git sparse-checkout set --no-cone ' /* ' ' !translations ' ' !translated_images '
```

**Đầu ra mong đợi:** Repository được tải về mà không có các thư mục dịch thuật hoặc ảnh minh họa ngoại ngữ.

**Kiểm tra:** Kiểm tra thư mục translations trong repo để đảm bảo nó không chứa dữ liệu.

**Chuyển tiếp:** Tiến hành cài đặt Python 3.12+ trong môi trường ảo.

### Bước 2: Xác minh môi trường ảo

**Đầu vào:** Terminal

**Lệnh thực thi:**

```bash
python --version
```

**Đầu ra mong đợi:** Kết quả hiển thị phiên bản 3.12 hoặc cao hơn (khuyến nghị 3.14.11).

**Kiểm tra:** Nếu version thấp hơn 3.12, cần nâng cấp Python trước khi cài đặt dependency của bất kỳ lesson nào.

**Chuyển tiếp:** Chọn phương thức chạy mô hình (Azure/Foundry/Local) và bắt đầu Lesson 01.

## Kết luận

Việc học tập hiệu quả không nằm ở số lượng code bạn clone, mà ở cách bạn tổ chức môi trường cho từng bài học. Hãy bắt đầu bằng lệnh sparse checkout để tiết kiệm tài nguyên và luôn kiểm tra file README của từng lesson thay vì dựa vào setup gốc. Sự chủ động này là chốt chặn quan trọng giúp bạn tránh được các lỗi phụ thuộc không đáng có.

## Giới hạn và lưu ý

- Khóa học có thể lỗi thời nhanh chóng do sự thay đổi API từ các nhà cung cấp mô hình.
- Khả năng tương thích giữa các thư viện Python có thể biến đổi khi sử dụng phiên bản cao hơn 3.14.11.
- Không đảm bảo tính ổn định tuyệt đối nếu người dùng bỏ qua hướng dẫn riêng trong README của từng bài.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- 1. [microsoft/generative-ai-for-beginners — Tài liệu dự án](<https://github.com/microsoft/generative-ai-for-beginners>) — truy cập 2026-12-31.
