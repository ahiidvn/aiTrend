# v3.2.8 — Completion-first Editorial Engine

## Mục tiêu và phạm vi

Nâng cấp trực tiếp từ ZIP v3.2.7, dựa trên report `52813422172-1.json` ngày 31/12/2026 (giờ Việt Nam). Lần chạy ghi nhận 125 request, 82 phản hồi thành công, 11 HTTP 400, 1.307,08 giây chờ retry, 842.615 token, không bài ready. Đây là số liệu quan sát, không phải benchmark trước/sau có kiểm soát.

Mục tiêu: hoàn tất bản thảo có thể sửa được trước khi đổi ứng viên, đồng thời giữ toàn bộ điều kiện phê duyệt. Không tạo bài cho đủ số lượng. Chính sách fresh-only, nguồn hiện tại, Free Tier, chống trùng, điểm sàn và duyệt thủ công được giữ nguyên.

## Thay đổi theo các lỗi QA

| Lỗi | Triển khai |
|---|---|
| BUG-01 HTTP 400 | `InvalidRequest` tách khỏi lỗi transient; lưu category allowlist + digest của request; không gọi lại request giống hệt trong cùng ứng viên. Drafting truyền lỗi lên cấp ứng viên. Riêng lỗi schema/context/output limit hoặc truncation có một nhánh schema đơn-slot và bớt ngữ cảnh lặp; sau khi chuyển schema không quay về batch đó. Không log raw provider message hoặc key. |
| BUG-02 recovery cost | `Gemini._wait` tính toàn bộ thời gian chờ thực hiện, kể cả rate window và candidate switch; cap tích lũy 480 giây/run, 240 giây/ứng viên với fresh production có deadline. Nếu không thể chờ hợp lệ, defer; không bỏ qua RPM/TPM/RPD/shared quota. |
| BUG-03 depth | Sau local repair có tiến bộ thực tế, có thể tiếp tục thêm vòng trong giới hạn sáu vòng; đích thiếu chiều sâu dùng append có phản hồi lỗi cụ thể và đổi section nếu lần trước không được giữ. Không dùng padding, hạ ngưỡng hoặc xóa phần tốt. |
| BUG-04 workflow | Tăng ràng buộc blueprint/drafting prompt về command, manual action và prompt. Sửa đúng step, nhận lại ứng viên sửa bị từ chối cùng field lỗi và lý do để xử lý tiếp. Không tự bịa lệnh, bỏ required prompt hoặc né validation. |
| BUG-05 SEO | Schema có `subject_name` và `subject_kind` gồm product, technology, method, concept, person, event, topic. Đối tượng phi sản phẩm phải xuất hiện trong bản thảo; không được gán tên product giả. Entity phải có mặt trong corpus. Feature headline không tự trở thành feature. Vẫn yêu cầu một SEO profile độc lập hợp lệ. |
| BUG-06 factual/editorial | Phân biệt factual claim, documented instruction, editorial inference, editorial recommendation, hypothetical example. Anchor và lý do của nhận định biên tập vẫn được kiểm tra; khẳng định vật chất/định lượng/capability không được miễn kiểm chứng. |
| BUG-07 semantic patch | Mỗi request dùng một schema Section, WorkflowStep, ProseContent, MetadataContent hoặc LimitationsContent. Code tự gắn block ID, không để model chỉ định block khác. Bảo toàn phần còn lại; chỉ nhận patch không tạo deterministic blocker hoặc mất depth. Rà soát đầy đủ bản thảo đổi digest. |
| BUG-08 research | Registry các đoạn trích gốc ngắn, ID bind source ID; resolve chính xác. Repair finding-index cụ thể với lựa chọn nguồn thật, giữ finding hợp lệ, kiểm tra trùng lặp, lượng/đơn vị và coverage. Hai wave giới hạn; không biến đoạn trích đúng thành tự động chứng minh ngữ nghĩa. |
| BUG-09 scheduling | Admission dựa trên thời gian còn lại và chi phí ứng viên đã đến review; 300–720 giây là ước tính tối thiểu, cap ứng viên tối đa 1.050 giây và reserve 60 giây. Bản thảo gần đạt (deficit <=100, <=2 lỗi local) có thể được thêm tối đa 150 giây một lần nếu còn reserve 180 giây và thời gian ứng viên còn dưới 240 giây. Không bắt đầu chu trình mới với quá ít thời gian. |
| BUG-10 observability | Report có request error category/signature, recovery budget events, candidate admission/runtime/disposition, prose rejection_details, workflow format_fields/introduced_errors, semantic requested/returned/changed blocks, research finding repair, strict audit reuse digest. |

## Luồng xử lý

Fresh collection → chọn ứng viên và admission → research có anchor → prewrite/blueprint → section-first + grounded workflow → local targeted completion → independent final quality + risk + strict release → final integrity + runtime checks → export MD/HTML, human review pending.

Repair hồ sơ đánh giá không tự viết lại nội dung. Các negative verdict vẫn chặn. Reuse strict audit chỉ cho hồ sơ PASS đã có trong cùng run, cùng article/topic/brief/evidence digest và qua `validate_record` lần nữa. Khi đổi nội dung, full review lại. Không đọc checkpoint hoặc audit từ run cũ.

## Các giá trị mặc định do DEV chọn

- Global recovery wait cap 480s; candidate wait cap 240s.
- Candidate time cap 1050s; admission 300–720s; reserve runner hiện có không đổi.
- Near-complete grace tối đa 150s một lần, không thể vượt global deadline.
- Compact section schema sau một request bị từ chối thuộc nhóm có khả năng sửa.
- Tất cả các giới hạn là guardrail điều phối, không phải tiêu chuẩn chất lượng hoặc thời gian provider đảm bảo.

Các giá trị này là heuristic an toàn ban đầu, chưa được hiệu chỉnh từ production v3.2.8. Scheduler ưu tiên hoàn tất **ứng viên hiện tại**; không xây thêm hàng đợi nhiều bản thảo bị ngắt để nạp lại sau đó. Blueprint workflow đã được ràng buộc ở prompt, còn kiểm tra thực thi/định dạng được thực hiện tại local validation/repair; không tuyên bố đã có validator hoàn chỉnh ngay ở blueprint. Bộ phân loại nhận định tăng độ chính xác nhưng không thể xác định toàn bộ entailment bằng regex. Các giới hạn này cần đo bằng run live, không tự động hạ gate.

## Deployment

1. Sao lưu/commit repository đang chạy. Giải nén overlay vào root và ghi đè file trong ZIP. Không xóa `config/`, `.github/`, `state/`, `reports/`, `output/`, `rejected/` hay secrets/variables.
2. Nếu đã pin `AI_TREND_EXPECTED_VERSION`, cập nhật sang `3.2.8` trong môi trường job hiện tại. Không sửa quota, không đổi chính sách Free Tier.
3. Chạy workflow Validate project; chạy `full` với `max_articles=1`, không giới hạn product/category/topic cho lần nghiệm thu. Kiểm tra đúng `application_version` và `git_sha`.
4. Chạy `python -m src.qa_acceptance reports/<run-id>.json` ở repo có đủ output tương ứng. Đây là kiểm tra consistency offline, không đánh giá chân lý độc lập hoặc thay thế kiểm duyệt người dùng. Cần ít nhất một article ready kèm Markdown, HTML, metadata, quality report, source/evidence/research và cùng digest; human approval vẫn pending.
5. Nếu không có ready, giữ report, state, raw checkpoint (đã qua bảo vệ bí mật), evidence snapshot và best revision để chẩn đoán. Không sử dụng các file đó làm editorial input ở lần chạy sau.

## Tiêu chí bất biến

Điểm >=90/100 và sàn theo từng criterion; tất cả mandatory quality, risk, strict release, integrity, runtime và source coverage; SEO profile hợp lệ, đủ unit/gate, digest thống nhất; không fake experience, unsupported factual claims, sao chép, output chưa kiểm chứng. Không publication tự động. Không thay đổi production settings, workflow, allowlist, quota ledger, state hoặc dữ liệu lịch sử.
