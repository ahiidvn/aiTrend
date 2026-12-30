# QA v3.2.0

## Kết quả kiểm thử mã nguồn

Python 3.13.5: `python -m pytest -q` → **308 passed in 24.94s** trên workspace v3.2.0. 295 test kế thừa và 13 test mới. `python -m compileall -q src tests` thành công. Các fixture cô lập secrets, state và cấu hình thật; giới hạn thời gian chờ quota được giả lập. Cấu hình fixture lịch sử chủ đích dùng whole_article; test mới bật deep/adaptive/fresh_only/section_first. Không sử dụng fixture làm cấu hình sản xuất.

## Các kiểm thử mới

Xem `tests/test_system_audit_v320.py`: chiến lược mặc định; URL code so với URL nội dung; slash-command và ưu tiên sửa bước hiện có; cùng bộ đếm; preview khi ID nguồn sai; nguồn repo không liên quan; alias GitHub chính xác; digest và tính lại điểm trước xuất; chặn chạy nhầm phiên bản; chuyển ứng viên khác loại phù hợp tín hiệu; thông báo giới hạn đơn nguồn; deficit cho mục ngắn được phép; kiểm thử tích hợp cả luồng.

Kịch bản tích hợp dùng Gemini/network mô phỏng: nhận khung bài; thiếu một slot, một slot dùng nguồn sai, HTTP 503 rồi fallback; chỉ yêu cầu lại phần thiếu; reviewer đánh giá âm tính một mục, sửa mục đó; kiểm tra lại chất lượng, thử prompt và kiểm duyệt đúng digest; xuất article.md/article.html. Khẳng định tính đúng của luồng và điều kiện xuất trong mô phỏng, không khẳng định nội dung thực tế đã đạt chất lượng hay nhà cung cấp thật luôn trả kết quả như fixture.

## Kiểm tra đóng gói

Bao gồm tài liệu ví dụ v2.7 mà 5 kiểm thử kế thừa cần đọc, tất cả module src và prompt, test và fixture, tài liệu phiên bản. Không có config sản xuất, API key, state hoặc output. Không thay đổi danh sách model/quota hay .github. Kiểm tra lại ZIP bằng môi trường giải nén độc lập trước khi giao.
