# QA v3.2.5 — kiểm thử kỹ thuật trước bàn giao

## Kết quả thực tế

- `python -m compileall -q src`: PASS.
- `python -m pytest -q`: **383 passed in 67.78s** trên code cuối, bao gồm 13 kiểm thử v3.2.5.
- Nhóm QA chuyên biệt v3.2.1–v3.2.5: 88 passed ở lần chạy tập trung trước chỉnh câu thông báo.
- Vòng full trước: 382 passed, 1 failed vì câu thông báo công cụ đích không chứa cụm từ mà test lịch sử mong đợi. Đã chỉnh cách diễn đạt giữ nguyên cảnh báo; chạy lại 14 ca liên quan đều pass; full cuối 383/383.
- Log full cuối: `docs/v325-final-full-tests.log`.

Các test dùng mock/synthetic provider và nguồn fixture, không gọi Gemini thật. Các integration tests xác nhận đúng hợp đồng xuất bài/không xuất bài, không đánh giá chất lượng ngôn ngữ của một model đang chạy thực tế. Không thực thi tính năng AI Mode, không truy cập tài khoản Google, không đăng Blogger.

## Regression incident v3.2.4

Artifact gốc `tests/fixtures/incidents/v324-article.md` có `publication_qa_passed: true` và `release_state: machine_accepted`. Khi chuyển nội dung về mô hình Article để replay:

- Phát hiện `INDIRECT_PROMPT` và `INCOMPLETE_ENUMERATION` từ chính bài thật.
- Phán định PASS cũ không có hồ sơ strict audit đúng digest: `MISSING_OR_STALE_RELEASE_AUDIT`.
- Với source fixture mô phỏng điều kiện Canvas/Calendar: phát hiện thiếu giới hạn phạm vi; thiếu hồ sơ theo feature phải bị từ chối.
- Không tái dựng giả snapshot gốc, không chạy lại live Gemini cho bài cũ. Phán định chặn ở mức contract/deterministic tests.

## Test coverage mới

| Test | Điều kiện |
|---|---|
| Real incident | Bài PASS cũ không đủ hồ sơ, bắt lỗi prompt/enumeration và scope |
| Positive exact audit / stale | Hồ sơ đúng có thể pass, đổi bài/nguồn hoặc verdict fail sẽ chặn |
| Unit/gate coverage | Không được bỏ hoặc trùng ID |
| Unmapped sentence | Không bù claim thiếu bằng các claim khác |
| Read-to-write/automation | Không chấp nhận quyền đọc thành quyền ghi; quote giả bị chặn |
| Privacy/scope N/A | Không cho N/A khi gate được kích hoạt |
| SEO/topic | Không cho metadata rỗng, entity bịa hoặc release chưa có căn cứ |
| Source restrictions | Kiểm Canvas/Calendar/Drive, phân biệt Hoa Kỳ/tiếng Anh |
| AI-generated summary | Loại bỏ widget tóm tắt có dấu mốc rõ ràng |
| Internal link | Chỉ lấy title/body của trang liên quan hợp lệ |
| Live configuration | Không cho giảm ngưỡng/điểm sàn, dùng chế độ yếu hoặc tắt prompt trials |
| Failed audit | Lỗi nhà cung cấp/thiếu response không tự PASS |
| Feature records | Không được bỏ hồ sơ subfeature quan trọng đã nhận diện |

## Release decision

**PASS kiểm thử kỹ thuật offline; sẵn sàng triển khai thử nghiệm trên repo, chưa phê duyệt vận hành sản xuất cuối cùng.** Tỷ lệ tạo bài thành công/độ chính xác ngữ nghĩa khi gọi Gemini Free Tier thật chưa đo; không cam kết 100% kết quả reviewer máy đúng. Human review là bước bắt buộc trước khi xuất bản. Giữ nguyên cấu hình/state/workflow lịch sử, cập nhật version guard nếu có.
