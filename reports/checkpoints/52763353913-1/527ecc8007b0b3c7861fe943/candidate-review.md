# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## DeepSeek Harness: Khám phá kiến trúc 'mọi thứ là plugin'

DeepSeek Harness (dsh) là một khung làm việc (harness) nguồn mở được thiết kế cho các ứng dụng agent, vận hành dựa trên kiến trúc linh hoạt 'mọi thứ là plugin' và được điều khiển bởi Cordis. Với những lập trình viên muốn xây dựng hoặc tùy biến hệ thống agent, đây là một lựa chọn đáng cân nhắc nhờ khả năng thay thế linh hoạt các thành phần từ model adapter đến tool registry. Tuy nhiên, dự án hiện đang ở giai đoạn 'developer preview', đồng nghĩa với việc người dùng cần chuẩn bị sẵn tâm lý cho những thay đổi phá vỡ tính tương thích trong tương lai gần.

## Hiểu về kiến trúc 'mọi thứ là plugin'

Điểm cốt lõi khiến DeepSeek Harness khác biệt chính là việc loại bỏ hoàn toàn các thành phần 'lõi' không thể thay thế. Mọi chức năng từ adapter cho mô hình ngôn ngữ (LLM), đăng ký công cụ (tool registry), nhật ký phiên làm việc (session log) cho đến chính vòng lặp của agent đều được cấu trúc dưới dạng plugin. Điều này đồng nghĩa với việc bạn có thể gắn thêm hoặc thay thế bất kỳ thành phần nào bằng cách gắn plugin vào hệ thống mà không cần chỉnh sửa trực tiếp vào mã nguồn chính, giúp giảm thiểu rủi ro khi tùy biến sâu.

Hệ thống vận hành thông qua các layer (lớp) được sắp xếp thứ tự khi khởi động (boot). Một profile trong dsh đơn thuần là sự kết hợp của các bundle được xếp chồng lên nhau. Thiết kế này dựa trên Cordis, nơi các dịch vụ, sự kiện và hiệu ứng có thể được đảo ngược (reversible effects) giúp hệ thống duy trì tính nhất quán khi plugin được gỡ bỏ. Cách tiếp cận này giúp nhà phát triển dễ dàng xây dựng các ứng dụng agent phức tạp, nhưng cũng đòi hỏi hiểu biết về cách các layer tương tác với nhau trong cây cấu hình khi khởi động.

Cấu trúc plugin này tạo ra sự phân tách rõ rệt giữa các dịch vụ logic và thành phần triển khai, cho phép người dùng thay đổi hành vi cốt lõi chỉ bằng cách sửa đổi file patch mà không tác động vào mã nguồn gốc. Mỗi layer khi được boot sẽ chồng lên các lớp trước đó, tạo thành một cây plugin hoàn chỉnh; cơ chế này cho phép các nhà phát triển tạo ra các profile ứng dụng chuyên biệt, nơi các thành phần như bộ đệm phiên hoặc công cụ lưu trữ có thể được tráo đổi linh hoạt tùy theo mục đích sử dụng. Tuy nhiên, tính linh hoạt này đòi hỏi người dùng phải nắm vững thứ tự ưu tiên của các layer để tránh việc các cấu hình cấp cao hơn ghi đè ngoài ý muốn lên các thiết lập cơ sở, gây ra lỗi trong quá trình thực thi agent.

## Quy trình khởi chạy cục bộ

Để kiểm tra hệ thống, người dùng có thể thực hiện theo hai cách chính tùy thuộc vào nhu cầu sử dụng hoặc đóng góp mã nguồn:

### Khởi chạy nhanh qua npm
Đây là cách đơn giản nhất để trải nghiệm Web UI mà không cần clone mã nguồn:
```bash
npx @deepseek-ai/dsh web
```
Lệnh này sẽ khởi chạy giao diện tại `http://127.0.0.1:3080` mặc định. Với các môi trường SSH, bạn có thể thêm flag `--no-open` để tránh việc hệ thống cố gắng mở trình duyệt cục bộ trên máy chủ. Cách này giúp bạn nhanh chóng đánh giá giao diện và luồng làm việc của agent mà không tốn công thiết lập môi trường build phức tạp.

### Khởi chạy từ mã nguồn
Để tham gia phát triển hoặc tùy biến sâu hệ thống, bạn cần thực hiện theo các bước sau:
```bash
git clone https://github.com/deepseek-ai/deepseek-harness.git
cd deepseek-harness
pnpm install
pnpm run build
pnpm dsh web
```
Việc `pnpm run build` là bắt buộc để chuẩn bị các tài nguyên (artifacts), sau đó `pnpm dsh web` sẽ sử dụng các thành phần này để chạy ứng dụng mà không cần phải biên dịch lại từ đầu. Lưu ý rằng dự án đang ở giai đoạn 'developer preview', nên việc build từ mã nguồn giúp bạn kiểm soát tốt hơn các thay đổi phá vỡ tính tương thích khi dự án cập nhật phiên bản mới liên tục. Chúng tôi khuyến nghị người dùng mới bắt đầu với lệnh npm để xác thực sự phù hợp của khung làm việc trước khi thực hiện các thiết lập môi trường phát triển đầy đủ.

Khi thực hiện build từ mã nguồn, quy trình này không chỉ tạo ra các tệp thực thi cần thiết mà còn đảm bảo rằng các dependency được đồng bộ hóa với phiên bản hiện tại của framework. Điều này cực kỳ quan trọng vì các thay đổi trong cách đóng gói bundle có thể ảnh hưởng trực tiếp đến khả năng tương thích của các plugin mà bạn đang phát triển. Sau khi build, người dùng có thể sử dụng lệnh `dump-config` để kiểm tra cây cấu hình cuối cùng được hệ thống nạp vào. Đây là bước kiểm chứng quan trọng giúp xác nhận rằng các plugin đã được đăng ký đúng thứ tự layer, giúp tránh các lỗi logic khó tìm trong môi trường vận hành thực tế. Việc tuân thủ đúng thứ tự build và kiểm tra file patch là phương pháp tốt nhất để duy trì ổn định cho môi trường phát triển cục bộ.

## Quản lý cấu hình và giới hạn kỹ thuật

Khả năng tùy biến mạnh mẽ đi kèm với độ phức tạp cao hơn trong quản lý cấu hình. Mỗi profile cấu hình được lưu trữ tại thư mục Harness home, nơi chứa các tệp `cordis.patch.yml` của người dùng. Để hiểu rõ cây cấu hình mà hệ thống của bạn đang sử dụng khi khởi động, bạn có thể chạy lệnh `dsh --profile web --dump-config`. Đây là công cụ quan trọng để xác thực xem các plugin đã được gắn kết đúng thứ tự hay chưa.

Một lưu ý kỹ thuật cần nhớ là nếu bạn không sử dụng chế độ `dsh-hmr` (Hot Module Replacement) trong quá trình phát triển, các thay đổi trong cấu hình sẽ chỉ có hiệu lực sau khi khởi động lại server. Ngoài ra, cần cẩn trọng với các thay đổi phá vỡ tính tương thích (breaking changes) vì hệ thống vẫn đang trong giai đoạn phát triển rất nhanh. Đối với các lập trình viên, việc quản lý các profile cần được thực hiện qua tệp `cordis.patch.yml` thay vì can thiệp trực tiếp vào mã nguồn cốt lõi để duy trì sự ổn định. Hiện tại, chưa có tài liệu kiểm thử hiệu năng hoặc xác nhận độc lập cho framework này, do đó người dùng nên giới hạn việc triển khai trên môi trường sản xuất khi chưa thực hiện các kiểm chứng kỹ thuật riêng trên hệ thống của mình. Đảm bảo bạn đã đọc qua các tài liệu bảo mật đi kèm dự án trước khi triển khai thực tế.

## Cân nhắc về độ ổn định và thực hành

Khi làm việc với các hệ thống dựa trên plugin như DeepSeek Harness, rủi ro lớn nhất thường đến từ việc thay đổi cấu hình mà thiếu các lớp kiểm tra (validation). Vì kiến trúc được xây dựng để thay thế mọi thành phần, một cấu hình plugin sai lệch có thể dẫn đến hệ thống không khởi động được hoặc hành vi agent không ổn định. Lập trình viên nên thực hiện quy trình sao lưu các tệp `cordis.patch.yml` trước khi áp dụng các thay đổi mới.

Đến thời điểm hiện tại, dự án chưa công bố lộ trình ổn định cụ thể và các thành phần cốt lõi vẫn đang thay đổi thường xuyên. Bạn cần thường xuyên theo dõi các thông báo cập nhật từ kho mã nguồn chính thức. Ngoài ra, thay vì thử nghiệm trực tiếp trên dữ liệu thật, hãy bắt đầu bằng cách sử dụng các profile mặc định và quan sát luồng sự kiện thông qua các công cụ logging của Cordis. Đây không phải là môi trường dành cho các ứng dụng yêu cầu SLA cao ở thời điểm hiện tại mà phù hợp hơn cho việc nghiên cứu kiến trúc agent composable.

Việc vận hành hệ thống trong giai đoạn này đòi hỏi sự chuẩn bị kỹ lưỡng cho các kịch bản lỗi do cấu hình, đặc biệt là khi tích hợp các plugin bên ngoài hoặc tùy chỉnh sâu vào layer hệ thống. Một chiến lược kiểm chứng hiệu quả là thực thi các cấu hình mới trong môi trường cô lập trước khi triển khai trên phiên bản chính, đảm bảo rằng các thay đổi không gây ra xung đột tại thời điểm boot. Lập trình viên cần lưu ý rằng mỗi plugin đóng góp vào context chung và các hiệu ứng hoàn toàn có thể đảo ngược thông qua Cordis; do đó, việc theo dõi nhật ký sự kiện hệ thống là chìa khóa để cô lập nguyên nhân khi phát sinh lỗi kết nối hoặc bất ổn hành vi agent. Ngoài ra, việc thiết lập chính sách kiểm duyệt chặt chẽ đối với các bundle plugin cũng giúp giảm thiểu rủi ro bảo mật trong quá trình phát triển nhanh chóng này.

## Kết luận

DeepSeek Harness cung cấp một nền tảng linh hoạt đáng kể nhờ kiến trúc plugin của Cordis. Đối với những lập trình viên thích khám phá sâu, đây là một môi trường tuyệt vời để xây dựng các agent tùy chỉnh. Tuy nhiên, do dự án đang trong giai đoạn 'developer preview', bạn nên cân nhắc rủi ro về các thay đổi cấu trúc trong tương lai và tận dụng lệnh `dump-config` thường xuyên để nắm bắt cấu hình hiện tại của hệ thống. Trước khi bắt đầu, đừng quên tham khảo các tài liệu bảo mật và hướng dẫn cụ thể trên repository chính thức.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn developer preview, có thể xuất hiện nhiều thay đổi gây mất tương thích.
- Tài liệu hiện tại dựa hoàn toàn vào dự án chính thức, chưa có các đối chiếu hay kiểm chứng hiệu năng từ bên thứ ba.
- Độ phức tạp khi cấu hình có thể cao hơn so với các framework agent truyền thống do cần quản lý các lớp plugin.
- Chưa có số liệu cụ thể về độ phổ biến hay các benchmark hiệu năng trong tài liệu chính thức.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-30.

- [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-30.

- [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2026-12-30.
