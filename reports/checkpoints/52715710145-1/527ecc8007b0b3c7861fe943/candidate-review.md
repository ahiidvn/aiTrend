# CHUA KIEM DUYET - KHONG DANG BLOG

Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.

## DeepSeek Harness: Tùy biến hệ thống Agent với kiến trúc Plugin

Khi xây dựng các hệ thống tác nhân (agent) tự động, việc bị ràng buộc bởi các lõi hệ thống cố định thường làm giảm khả năng tùy biến và mở rộng. DeepSeek Harness (dsh) tiếp cận bài toán này bằng triết lý "mọi thứ là plugin", cho phép thay thế từ bộ điều hợp model cho đến cơ chế ghi nhật ký phiên làm việc thông qua các cấu hình phân lớp. Điều mình quan tâm là làm thế nào để tận dụng tính linh hoạt này mà không rơi vào ma trận phức tạp của các cấu hình chồng chéo. Lưu ý rằng dự án hiện vẫn đang trong giai đoạn phát triển sớm (developer preview), nơi mà sự thay đổi cấu trúc diễn ra liên tục.

## Kiến trúc Plugin: Cơ chế của sự linh hoạt

Kiến trúc "mọi thứ là plugin" của DeepSeek Harness (dsh) không chỉ là một cách gọi hoa mỹ, mà là nền tảng cốt lõi định nghĩa cách hệ thống này vận hành. Thay vì xây dựng một lõi cứng (privileged core) đóng vai trò trung tâm, dsh dựa trên framework Cordis, nơi mọi thành phần—từ bộ điều hợp model, bộ đăng ký công cụ (tool registry), cho đến cơ chế ghi nhật ký phiên làm việc—đều được đối xử như các plugin bình đẳng. Điều này quan trọng vì nó loại bỏ sự phụ thuộc vào các cấu trúc mặc định cố định. Khi bạn cần mở rộng hệ thống, thay vì phải can thiệp trực tiếp vào mã nguồn lõi, bạn chỉ cần mount một plugin mới vào ngữ cảnh chia sẻ của hệ thống. Mỗi plugin đóng góp dịch vụ, sự kiện và hiệu ứng có thể đảo ngược mà không yêu cầu lõi hệ thống phải biết trước về sự tồn tại của chúng. Khả năng này biến hệ thống thành một thực thể linh hoạt, nơi người phát triển có toàn quyền kiểm soát các lớp logic mà không sợ làm hỏng cấu trúc tổng thể.

Sự linh hoạt này thực sự là một con dao hai lưỡi. Trong các hệ thống truyền thống, việc thay thế một thành phần cốt lõi thường đòi hỏi chỉnh sửa cấu hình hệ thống hoặc biên dịch lại mã nguồn. Với dsh, vì mọi thành phần đều là plugin, bạn có thể thực hiện thay đổi bằng cách cung cấp các bản ghi cấu hình bổ sung thông qua các file patch. Việc không có một "lõi đặc quyền" nào được cố định nghĩa là bạn có thể định nghĩa lại hành vi của toàn bộ hệ thống ngay tại thời điểm khởi chạy. Tuy nhiên, điều này cũng đặt ra yêu cầu cao về việc hiểu rõ cách các plugin tương tác với nhau trong ngữ cảnh chung, đặc biệt là khi bạn quyết định thay thế các thành phần nhạy cảm như bộ quản lý công cụ hay bộ adapter cho model.

## Hệ thống Profile và Bundle: Cách xây dựng cây cấu hình

Việc kiểm soát cách hệ thống khởi chạy đòi hỏi người dùng phải hiểu rõ cơ chế chồng lớp (layering) của các profile và bundle. Tại thời điểm boot, một phiên bản dsh vận hành giống như một cây plugin được xây dựng từ các lớp đã được sắp xếp thứ tự. Một profile đóng vai trò là cấu hình tổng thể, lưu trữ danh sách các bundle cần chồng lên nhau, cũng như các file patch tùy chỉnh của chính bạn. Điểm cần lưu ý ở đây là thứ tự các lớp này quyết định ưu tiên của cấu hình cuối cùng. Các lớp được áp dụng theo một thứ tự cố định, và sự thay đổi trong YAML cuối cùng sẽ xác định cách hệ thống thực thi. Khi bạn muốn thay đổi hành vi, bạn không thay đổi mã nguồn, mà là tạo các file patch đè lên các bundle gốc. Việc nắm vững thứ tự chồng lớp này giúp bạn tránh được sự nhầm lẫn khi debug các cấu hình phức tạp, bởi vì mọi thứ mà một bundle chèn vào đều có thể bị ghi đè bởi các lớp nằm phía trên nó.

Trong kiến trúc của dsh, các profile được lưu trữ tại thư mục chính (Harness home) và đóng vai trò như một bản mẫu cấu hình. Mỗi profile định nghĩa danh sách các bundle cần được chồng lên nhau. Điều thú vị là các bundle này không chỉ là những thành phần tách biệt, mà là các định dạng phân phối cấu hình Cordis và mã nguồn mà chúng mount vào hệ thống. Vì các lớp được áp dụng theo thứ tự cố định từ danh sách trống, bất kỳ nội dung nào được chèn vào bởi một lớp thấp hơn đều có thể bị thay thế hoàn toàn bởi các lớp nằm phía trên nó trong cây cấu hình. Cấu trúc này tạo ra một cơ chế linh hoạt cho phép tùy biến hệ thống mà không cần sửa đổi lõi, miễn là bạn kiểm soát được thứ tự ưu tiên của các lớp bundle đang được nạp vào máy tính của mình.

## Workflow nghiệm thu cấu hình với lệnh --dump-config

Khi bắt đầu khám phá một hệ thống linh hoạt như DeepSeek Harness, rủi ro lớn nhất không nằm ở việc thiếu tài liệu mà ở việc chúng ta quá tin tưởng vào cấu hình mặc định. Thay vì phỏng đoán về cách các lớp bundle đang tương tác với nhau, cách tốt nhất là yêu cầu hệ thống tự “trình bày” cấu trúc đang chạy. Lệnh `dsh --profile web --dump-config` chính là công cụ nghiệm thu quan trọng giúp bạn nhìn thấy cây plugin thực tế được khởi chạy trên chính môi trường của mình, thay vì dựa vào các sơ đồ template trong tài liệu.

Việc thực thi lệnh này cho phép bạn xác nhận thứ tự ưu tiên của các lớp (layers) đã được nạp đúng như ý định hay chưa. Đây là bước kiểm chứng không thể bỏ qua trước khi thực hiện bất kỳ thay đổi nào qua file `cordis.patch.yml`. Nếu bạn đã thực hiện các bước mount thêm plugin hoặc thay đổi cấu hình, việc xuất cấu hình ra để đối chiếu sẽ giúp bạn phát hiện sớm các xung đột trong thứ tự lớp mà nếu không có lệnh này, bạn sẽ rất khó debug khi hệ thống gặp lỗi runtime. Hãy coi đây là một thủ tục định kỳ để đảm bảo rằng các thay đổi của bạn đang thực sự được ghi nhận và áp dụng đúng vị trí trong cây plugin.

Khi chạy lệnh này, hãy quan sát các dòng cấu hình được xuất ra. Mỗi dòng trong đó đều là một phần của cây plugin và quan trọng hơn, bất kỳ thành phần nào hệ thống hiển thị đều có khả năng bị thay thế bởi một bản patch tùy chỉnh của chính bạn. Nếu kết quả xuất ra không khớp với kỳ vọng, đó là dấu hiệu rõ ràng cho thấy thứ tự các lớp trong profile đang gặp vấn đề, đòi hỏi bạn phải kiểm tra lại cấu trúc các bundle hoặc thứ tự khai báo trong profile đó. Cách tiếp cận này giúp bạn kiểm soát hoàn toàn hệ thống mà không cần phải đoán mò mỗi khi hệ thống có hành vi lạ.

## Rủi ro và giới hạn trong giai đoạn Developer Preview

Một điều bạn cần đặc biệt lưu tâm là DeepSeek Harness hiện vẫn đang trong giai đoạn phát triển sớm (developer preview). Điều này đồng nghĩa với việc các cấu trúc cốt lõi, bao gồm cả cách plugin được nạp hoặc giao tiếp với framework Cordis, có thể thay đổi bất kỳ lúc nào. Dự án đã đưa ra cảnh báo rõ ràng rằng sẽ có những thay đổi gây mất tương thích (compatibility-breaking changes), vì vậy việc xây dựng một hệ thống tác nhân dựa trên framework này đòi hỏi bạn phải chấp nhận sự không ổn định trong ngắn hạn.

Sự đánh đổi ở đây là rất rõ ràng: kiến trúc "mọi thứ là plugin" mang lại khả năng tùy biến cực cao, cho phép bạn thay thế từ bộ điều hợp model cho đến cơ chế ghi nhật ký mà không cần can thiệp vào lõi hệ thống. Tuy nhiên, cái giá phải trả là sự phức tạp trong việc quản lý cấu hình. Bạn không nên thay đổi trực tiếp mã nguồn lõi mà hãy tập trung vào việc tạo các patch file (`cordis.patch.yml`) để mount plugin. Khi dự án cập nhật, các bản vá này cũng cần được rà soát lại để tránh xung đột với cấu trúc mới. Nếu bạn đang tìm kiếm một hệ thống đã sẵn sàng cho sản xuất (production-ready) và yêu cầu tính ổn định tuyệt đối của API, có lẽ đây chưa phải là thời điểm thích hợp để bắt đầu một dự án quy mô lớn với dsh.

## Quy trình thực hành từng bước

*Các bước dưới đây là hướng dẫn đề xuất, chưa được chạy thử trên môi trường thực. Hãy kiểm tra kết quả thực tế trước khi chuyển bước.*

### Bước 1: Xác minh cài đặt

**Đầu vào:** Cài đặt Node.js và chạy ứng dụng qua npx từ package chính thức.

**Lệnh thực thi:**

```bash
npx @deepseek-ai/dsh web
```

**Đầu ra mong đợi:** Khởi chạy Web UI tại địa chỉ local host mặc định.

**Kiểm tra:** Trình duyệt tự động mở hoặc có thể truy cập được Web UI qua URL local host.

**Chuyển tiếp:** Tiến hành khám phá cấu hình plugin.

### Bước 2: Kiểm tra cấu hình boot

**Đầu vào:** Sử dụng tham số --dump-config để in ra cấu trúc cây plugin thực tế.

**Lệnh thực thi:**

```bash
dsh --profile web --dump-config
```

**Đầu ra mong đợi:** Danh sách các layer và plugin được nạp trong phiên chạy hiện tại.

**Kiểm tra:** So sánh đầu ra với thứ tự các layer dự kiến trong cordis.patch.yml.

**Chuyển tiếp:** Điều chỉnh tùy biến cấu hình dựa trên kết quả dump.

## Kết luận

Việc sử dụng DeepSeek Harness đòi hỏi người phát triển phải thay đổi tư duy từ cấu hình cố định sang quản lý cấu trúc cây plugin. Sự linh hoạt mà dsh mang lại là công cụ mạnh mẽ để tùy biến hệ thống agent, miễn là bạn chấp nhận việc theo sát các thay đổi cấu trúc và tuân thủ các quy trình kiểm chứng bằng lệnh dump-config thay vì dựa vào các giả định. Trước khi quyết định đưa framework này vào workflow, hãy cân nhắc mục tiêu dự án: nếu tính ổn định API là ưu tiên hàng đầu, các dự án ở giai đoạn preview này có thể gây nhiều khó khăn trong quản lý debug.

## Giới hạn và lưu ý

- Dự án đang trong giai đoạn phát triển sớm, sẽ xảy ra các thay đổi gây mất tương thích (breaking changes).
- Độ ổn định của API plugin chưa được kiểm chứng cho các môi trường sản xuất lâu dài.
- Khả năng gỡ lỗi các cấu hình phức tạp đòi hỏi hiểu rõ thứ tự layer, điều này làm tăng độ khó cho người dùng mới.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [deepseek-harness/docs/architecture.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md>) — truy cập 2026-12-30.

- [deepseek-ai/deepseek-harness — Tài liệu dự án](<https://github.com/deepseek-ai/deepseek-harness>) — truy cập 2026-12-30.

- [deepseek-harness/README.zh.md at master · deepseek-ai/deepseek-harness](<https://github.com/deepseek-ai/deepseek-harness/blob/master/README.zh.md>) — truy cập 2026-12-30.
