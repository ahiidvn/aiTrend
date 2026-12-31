# Báo cáo DEV QA — v3.2.9

## Kết quả

- Baseline v3.2.8: 440 kiểm thử. Toàn bộ 45 tệp test/fixture cũ giữ nguyên từng byte.
- Thêm 25 kiểm thử (gồm tham số hóa) từ tình huống production v3.2.8: `tests/test_validator_recovery_v329.py`.
- Chạy toàn bộ: `python -m pytest -q` — **465 passed in 115.80s (0:01:55)**, exit 0. Log: `docs/v329-final-tests.log`.
- `python -m compileall -q src` và AST parse: PASS.
- CLI `--mode validate`, isolated test configuration, version guard 3.2.9: PASS, exit 0, không gọi Gemini. Đây không phải xác minh Free Tier model của tài khoản thật.
- Acceptance checker với report lỗi v3.2.8 `52887394038-1`: từ chối đúng phiên bản/kết quả, exit 1.

## Kiểm thử hồi quy mới

| Nhóm | Kết quả offline |
|---|---|
| Incident shape | 164 API requests, 1.860.852 token, 6 manuscripts, 0 ready, 3 scores 94–96; 6 Publication QA record none; thiếu slot AutoGPT 4. |
| CLI grammar | 9 lệnh được nhận diện; 4 câu prose không bị nhận thành CLI. Không thực thi lệnh. |
| Command evidence | Exact inline source invocation; thay flag khác không được công nhận. |
| Action mapping | Exact DeepSeek source excerpt có clone/install/build được nhận diện; installation không chứng minh write capability khác; read-only không thành write. |
| URL / remote execution | Exact Caveman URL trong command literal được phân biệt với raw prose URL; unknown URL, private URL và remote shell pipe vẫn bị chặn đúng ngữ cảnh. |
| Publication QA | Phục hồi sáu invalid records thực tế với reviewer mô phỏng; giữ điểm và digest; valid records giữ nguyên; negative verdict không bị đổi. |
| Gate recovery | Sau khi practical_validation còn thiếu, cùng digest chỉ yêu cầu gate đó; toàn bộ units giữ nguyên; validate_record PASS khi record mới hợp lệ. |
| Incremental audit | Sửa conclusion chỉ đánh giá lại unit conclusion; chạy lại gate/feature/SEO tổng thể, digest khác; kết quả được kiểm tra độc lập. |
| SEO entity | Chỉ thay slot lỗi, giữ subject và các trường khác; chọn ID literal từ registry. |
| Section slot | Chèn đúng slot bắt buộc bị mất; không thay nhầm section kế tiếp. |
| Scheduler | Ưu tiên Publication QA, giữ giới hạn thời gian/attempt, không carry-over. |
| End-to-end | Hai ứng viên mới bị loại vì 6 Publication QA ID sai. Sau vòng fresh, hàng đợi chọn một ứng viên, phục hồi QA record, Strict Release Audit, Prompt Trial, Final Integrity và export Markdown/HTML PASS. Core review/blueprint mỗi ứng viên chỉ một lần; digest ứng viên được phục hồi không đổi. Hai rejected vẫn lưu; một ready, một history, pending=0, resumed_checkpoints rỗng. |

## Giới hạn và tiêu chí nghiệm thu production

Fixture `tests/fixtures/incidents/v328-run-52887394038-1.json` chứa trích đoạn report thật, **không phải bản thảo/evidence snapshot đầy đủ**. Lệnh n8n bị từ chối và entity SEO sai không có nguyên văn trong report; test dùng mẫu mô phỏng cho hai trường hợp này. Bộ kiểm thử provider được viết theo hợp đồng dữ liệu và không gọi Gemini, không đánh giá thay chất lượng bài blog thực. CLI/URL/action/anchor checks là kiểm tra tĩnh cần thiết, không thay thế chứng minh ngữ nghĩa, thử sản phẩm hoặc duyệt độc lập. Không tuyên bố đã sửa mọi false positive/negative.

Chưa có API key, quyền repository hoặc Actions thực tế trong môi trường DEV. Production status: **NOT YET VERIFIED**. Không có bài blog thật nào được xuất bản bởi lần kiểm thử này. Chỉ nghiệm thu sau khi run `full` mới báo đúng 3.2.9, có ít nhất một bài ready thực tế trong đợt nghiệm thu, `qa_acceptance` thành công, đủ output/evidence, tất cả gate đạt và người biên tập kiểm chứng nội dung. Không yêu cầu xuất bài bằng mọi giá.

Xem `VALIDATOR-RECOVERY-v3.2.9.md` cho trạng thái 15 yêu cầu, luồng khôi phục, chính sách và giới hạn triển khai.
