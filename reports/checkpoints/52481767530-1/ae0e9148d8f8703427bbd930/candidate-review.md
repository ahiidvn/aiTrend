# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## Tối ưu văn phong tự nhiên với Humanizer: Hướng dẫn kỹ năng Agent

Văn bản tạo ra từ các công cụ AI thường mang giọng điệu cứng nhắc, dễ nhận biết và thiếu sự tự nhiên. Kỹ năng agent Humanizer trên GitHub hỗ trợ người dùng viết lại các đoạn văn tiếng Anh sao cho giống với văn phong con người hơn. Bài viết này hướng dẫn quy trình vận hành công cụ và phương pháp kiểm soát nội dung đầu ra hiệu quả.

*Nguồn đối chiếu: [1](<https://github.com/blader/humanizer>).*

## Cơ chế kiểm tra mẫu viết tự nhiên

Humanizer vận hành bằng cách đối chiếu văn bản với 26 mẫu viết được đúc kết từ các tài liệu về dấu hiệu nhận biết văn bản AI trên Wikipedia. Các mẫu này được sắp xếp theo thứ tự ưu tiên; những dấu hiệu yếu hơn chỉ kích hoạt khi kết hợp cùng các yếu tố khác. Trước khi thực hiện thay đổi, công cụ sẽ đọc toàn bộ bản nháp để hiểu ngữ cảnh, từ đó cắt bỏ các phần rườm rà và điều chỉnh giọng điệu. Nếu một bản nháp đã đạt tiêu chuẩn, công cụ sẽ không can thiệp.

*Nguồn đối chiếu: [1](<https://github.com/blader/humanizer>).*

## Đồng bộ hóa phong cách cá nhân

Để văn bản phản ánh đúng sắc thái riêng, bạn có thể cung cấp mẫu viết cá nhân cho agent. Humanizer sử dụng các mẫu này chỉ để áp dụng cách diễn đạt, trong khi vẫn duy trì các sự kiện cốt lõi từ bản nháp gốc. Điều này đặc biệt hữu ích khi cần chuyển đổi các thông báo thương mại hoặc tài liệu kỹ thuật khô khan sang ngôn ngữ giao tiếp tự nhiên mà không làm thay đổi nội dung cần truyền tải. Humanizer uses the sample for style only and takes the facts from your draft.

*Nguồn đối chiếu: [1](<https://github.com/blader/humanizer>).*

## Kiểm soát rủi ro thông tin phát sinh

Một lưu ý quan trọng là Humanizer có khả năng tự bổ sung các chi tiết cụ thể không tồn tại trong bản nháp ban đầu. Do đó, quy trình rà soát lại văn bản trước khi xuất bản là bắt buộc. Nếu yêu cầu tính chính xác tuyệt đối, người dùng có thể chỉ định agent sử dụng nghiêm ngặt các sự kiện đã cung cấp từ bản nháp ban đầu. Humanizer can add specific facts that weren't in your draft, so check new details before you publish.

*Nguồn đối chiếu: [1](<https://github.com/blader/humanizer>).*

## Xử lý văn bản với tệp tin và yêu cầu cụ thể

Khi làm việc trên các tệp tin, Humanizer có khả năng xử lý văn bản mà vẫn giữ nguyên cấu trúc mã nguồn, siêu dữ liệu hoặc các liên kết. Người dùng cũng có thể linh hoạt yêu cầu agent thực hiện các tác vụ cụ thể như: chỉ lấy phần văn bản đã viết lại, yêu cầu giải thích ngắn gọn về các thay đổi, hoặc chỉ đánh giá bản nháp có mang dấu hiệu AI hay không. The rewrite and a short explanation Humanize this and show the edits.

*Nguồn đối chiếu: [1](<https://github.com/blader/humanizer>).*

## Bộ prompt nhiều bước: từ ý tưởng đến sản phẩm

*Quy trình minh họa do hệ thống đề xuất, chưa được chạy thử; hãy điều chỉnh theo công cụ và kiểm tra đầu ra từng bước.*

### Bước 1: Soan prompt Humanizer

**Đầu vào:** Nguon input gom ban nhap thuong mai can xu ly va bo mau van phong tu nhien duoc cung cấp truoc do boi nguoi dung.

**Prompt AI:**

```text
[CONTEXT] Bien tap vien su dung ky nang agent Humanizer de loai bo cac dau vet van ban AI dua tren 26 mau nhan dien cua Wikipedia. [INPUT: draft_text] la noi nguoi dung cung cap ban nhap goc can chinh sua va [INPUT: writing_sample] la mau giong van tu nhien. [TASK] Doc toan bo ban nhap va mau van phong. Phan tich cac dau hieu van ban may moc, cat giam tu ngu rom ra, sau do viet lai van ban sao cho giong giong van tu nhien cua nguoi dung nhung van giu nguyen cac su kien va thong so cot loi tu ban nhap goc. [CONSTRAINTS] Khong tu y thay doi cac so lieu hoac thong tin thuc te. Neu co thong tin moi phat sinh, can canh bao cho nguoi dung. [OUTPUT] Tra ve doan van da duoc humanize kem theo danh sach cac thay doi neu duoc yeu cau. [QUALITY CHECK] Kiem tra xem cac su kien goc co duoc giu nguyen khong, dong thoi xac nhan doan van da loai bo duoc giong dieu AI.
```

**Đầu ra mong đợi:** Van ban da duoc chinh sua lai de tro nen tu nhien hon, loai bo cac bieu dat cung nhac nhung van bao toan toan bo thong tin thuc te ban dau.

**Kiểm tra:** So sanh ban nhap truoc va sau khi xu ly de dam bao khong co su kien nao bi bop méo, dong thoi kiem tra xem cac tu ngu thua da duoc cat giam hay chua.

**Chuyển tiếp:** Ket qua duoc chuyen sang buoc kiem tra thu cong va xac nhan chi tiet truoc khi xu ly buoc tiep theo.

### Bước 2: Soạn prompt Humanizer chỉnh sửa văn bản

**Đầu vào:** Người dùng đã cài đặt kỹ năng agent Humanizer, chuẩn bị sẵn bản nháp cần loại bỏ giọng văn AI và mẫu văn bản phong cách cá nhân nếu muốn áp dụng.

**Prompt AI:**

```text
[CONTEXT]
Bạn là một trợ lý AI chuyên thực hiện kỹ năng Humanizer dựa trên kho lưu trữ blader/humanizer nhằm loại bỏ các dấu hiệu văn bản máy móc, rườm rà hoặc cứng nhắc.

[INPUT]
[INPUT: draft_text] là đoạn văn bản gốc tiếng Anh hoặc tài liệu kỹ thuật cần được viết lại cho tự nhiên.
[INPUT: writing_sample] là tùy chọn mẫu văn bản do người dùng cung cấp để tham khảo giọng điệu, phong cách cá nhân.

[TASK]
Thực hiện quy trình đọc toàn bộ đoạn văn bản gốc được cung cấp, kiểm tra đối chiếu với 26 mẫu viết nhận diện văn bản AI theo tài liệu nền tảng. Tiến hành viết lại các câu chữ mang âm hưởng máy móc thành văn phong tự nhiên, loại bỏ các từ ngữ rườm rà không cần thiết nhưng phải bảo toàn hoàn toàn các thông tin thực tế, số liệu, trích dẫn và kết luận ban đầu của tác giả.

[CONSTRAINTS]
Không được tự ý bịa đặt hoặc thêm thắt các sự kiện, số liệu mới không có trong bản nháp gốc. Tuyệt đối không thay đổi thông tin thực tế cốt lõi. Nếu có sự mơ hồ hoặc thiếu dữ liệu, hãy yêu cầu người dùng xác nhận thay vì tự suy diễn nội dung bên ngoài phạm vi cho phép.

[OUTPUT]
Trả về kết quả dưới dạng một đoạn văn bản đã được viết lại hoàn chỉnh cùng với phần giải thích ngắn gọn liệt kê các điểm đã thay đổi so với bản nháp ban đầu.

[QUALITY CHECK]
Kiểm tra xem các từ ngữ rườm rà đã được cắt giảm hay chưa; xác minh rằng tất cả các số liệu, sự kiện cốt lõi đều trùng khớp hoàn toàn với bản nháp gốc. Nếu phát hiện thấy chi tiết mới xuất hiện không có nguồn gốc từ bản nháp, hãy thực hiện chỉnh sửa lại ngay lập tức trước khi xuất bản.
```

**Đầu ra mong đợi:** Văn bản hoàn chỉnh đã được viết lại theo phong cách tự nhiên, loại bỏ các biểu đạt cứng nhắc kèm theo danh sách giải thích chi tiết các điểm đã thay đổi.

**Kiểm tra:** So sánh văn bản đã sửa với bản nháp ban đầu để đánh giá số lượng từ rườm rà được cắt giảm, đồng thời rà soát từng chi tiết số liệu để đảm bảo không bị sai lệch hoặc phát sinh thông tin mới không có thực.

**Chuyển tiếp:** Kết quả văn bản đã chỉnh sửa được chuyển sang bước kiểm tra đối chiếu sự kiện cốt lõi và phê duyệt trước khi xuất bản.

### Bước 3: Dong bo phong cách và đối chiếu sự kiện

**Đầu vào:** Nguoi dung cung cap mot mau van ban tu viet de lam mau giong dieu kem theo ban nhap goc can xu ly thong qua ky nang agent Humanizer tren nen tang ho tro.

**Prompt AI:**

```text
[CONTEXT]
Nguoi dung dang su dung ky nang agent Humanizer de chuyen doi mot ban nhap co giong dieu giong AI sang giong van tu nhien giong nhu do chinh nguoi dung viet dua tren mau van ban ca nhan.

[INPUT]
[INPUT: user_sample_and_draft]
Hai thanh phan bat buoc ma nguoi dung phai cung cap la:
1. Mau van ban do chinh nguoi dung viet (Writing sample): 2 hoac 3 doan van trong cung the loai.
2. Ban nhap goc (Draft): Doan van ban can duoc bien tap lai.

[TASK]
Thuc hien doc ky ban nhap goc va mau van ban cua nguoi dung. Ap dung 26 mau nhan dien dau vet van ban AI dua tren tai lieu cua Wikipedia de tim kiem cac bieu dat cung nhac, tu ngu rom ra hoac giong dieu may moc. Dieu chinh giong van cho phu hop voi mau van ban cua nguoi dung nhung tuyet doi giu nguyen cac su kien, so lieu, trich dan va ket luan tu ban nhap goc. Neu co bat ky chi tiet moi nao phat sinh them trong qua trinh viet lai, hay ghi chu ro hoac loai bo de dam bảo tinh xac thuc.

[CONSTRAINTS]
Chi su dung mau van ban cua nguoi dung de tham khao phong cach, khong duoc sao chep noi dung su kien tu mau do sang ban nhap. Neu thieu du lieu hoac ban nhap khong du ro rang, hay yeu cau nguoi dung bo sung truoc khi tien hanh. Khong tu y sang tao hoac them thong tin ngoai le ma khong co trong ban nhap goc.

[OUTPUT]
Cung cấp văn bản hoàn thiện sau khi đã được chỉnh sửa theo phong cách cá nhân, kèm theo danh sách ngắn gọn giải thích các thay đổi đã thực hiện và các điểm cần lưu ý về chi tiết mới phát sinh.

[QUALITY CHECK]
Kiem tra xem van ban sau khi chinh sua da loai bo duoc cac bieu dat AI thuong gap chua. Doi chieu tung so lieu va su kien trong ban sua so voi ban nhap goc de dam bao khong co thong tin nao bi sai lech hoac bi them vao sai quy dinh. Neu phat sinh chi tiet ngoai le, yeu cau nguoi dung xac nhan lai.
```

**Đầu ra mong đợi:** Van bản hoàn thiện được viết lại theo phong cách tự nhiên khớp với mẫu cá nhân, loại bỏ các biểu đạt máy moc kèm theo danh sách giải thích chi tiết các điểm đã thay đổi.

**Kiểm tra:** So sánh văn bản kết quả với bản nháp gốc để kiểm tra xem số lượng từ ngữ rườm rà đã được cắt giảm chưa, đồng thời rà soát từng chi tiết mới xuất hiện để bảo đảm không bị sai lệch dữ liệu trước khi xuất bản.

**Chuyển tiếp:** Kết quả văn bản đã chỉnh sửa và báo cáo chi tiết được chuyển sang bước kiểm tra đối chiếu sự kiện cốt lõi và phê duyệt cuối cùng.

## Kết luận

Việc sử dụng kỹ năng Humanizer giúp giảm bớt sự cứng nhắc của các văn bản tạo bởi AI thông qua việc đối chiếu với các mẫu viết tiêu chuẩn. Tuy nhiên, người dùng cần thực hiện bước kiểm tra các chi tiết mới phát sinh và đối chiếu sự kiện trước khi công bố để đảm bảo chất lượng nội dung cuối cùng.

*Nguồn đối chiếu: [1](<https://github.com/blader/humanizer>).*

## Giới hạn và lưu ý

- Công cụ hiện tại chủ yếu tập trung xử lý văn bản tiếng Anh.
- Chưa có đối chiếu độc lập từ các nguồn ngoài tài liệu của dự án.
- Khả năng phát sinh thêm thông tin mới đòi hỏi sự kiểm soát và rà soát chặt chẽ từ người dùng.

## Nguồn tham khảo

- [1] [GitHub - blader/humanizer: Agent skill that removes signs of AI-generated writing from text](<https://github.com/blader/humanizer>) — GitHub prompt engineering projects; xuất bản 2026-01-18; cập nhật 2026-12-29; truy cập 2026-12-29.

*Bài viết được hỗ trợ bởi AI từ các nguồn công khai; cần kiểm duyệt trước khi xuất bản.*
