# v3.3.4 — Convergent Editorial Completion

## 1. Phạm vi và nguyên tắc

Nâng cấp toàn bộ overlay mã nguồn v3.3.3 dựa trên QA run `52931040130-1`. Run đó kết thúc QUALITY_REJECTED: 12 ứng viên nghiên cứu, 10 prewrite rejection, 2 manuscript không qua local preflight, 0 final quality review, 95 API attempts. Không tăng số retry vô điều kiện hoặc hạ chuẩn để tạo output. Mục tiêu là nâng xác suất hoàn thành bài thực sự đủ chất lượng trong ngân sách Free Tier.

Luồng quyết định: fresh discovery -> research and scope -> exact evidence registry -> Knowledge Map -> validated Blueprint -> section-first drafting -> convergence planning and typed repair -> local preflight -> independent quality and source substance review -> Strict Release/Integrity/prompt tests -> validated artifacts -> human editorial decision. Bản đồ, dàn bài, sửa nội dung và admission chỉ tạo ứng viên, không có quyền phê duyệt xuất bản. Không đưa dữ liệu từ checkpoint/bản nháp cũ vào run mới. Giữ cấu hình, workflow, lịch sử, quota, secret và dữ liệu production hiện có.

## 2. Thay đổi liên thông

| QA ID | Mô-đun | Giải pháp |
|---|---|---|
| 01–03 | `substance.py`, `knowledge_map.md` | Registry ID gắn chính xác chunk, source, offset và excerpt; cửa sổ 12/20 token phân tách khoảng trắng; không fuzzy match. Schema wire tách core (1–6 yêu cầu) và context/out_of_scope (không requirements). Chỉ sửa các chunk không hợp lệ; khóa các chunk đã hợp lệ. Kiểm tra toàn map sau merge. |
| 04, 16 | `substance.py` | Ghi activation reason, số chunk và source digest. Giữ reverse coverage nguồn chính dài từ 2.200 ký tự chuẩn hóa; nguồn ngắn dùng review hiện có. Đây là cải tiến chẩn đoán, chưa phải mở rộng reverse sweep ra mọi nguồn/mọi loại bài. |
| 05–06 | `drafting.py`, `blueprint_repair.md` | Xác định slot thiếu, heading/question/contribution xung đột, knowledge IDs thiếu/trùng/ngoài registry; sửa slot và assignment có mục tiêu, giữ metadata/workflow hợp lệ. Không monolithic fallback trong section-first. Kiểm tra knowledge terms của từng section; giữ slot hợp lệ và phục hồi slot thiếu. |
| 07–08 | `editorial_convergence.py`, `completion.py`, `precision_repair.py`, `append_prose.md` | Phân bổ thiếu narrative trên cả section yếu và section đủ floor nhưng còn thiếu phân tích; append hoạt động khi đồng thời thiếu total và developed section, ưu tiên giữ prose tốt. Chuyển cách sửa khi không tiến triển, chặn yêu cầu tương đương cùng digest. |
| 09–10 | `local_completion.py` | Lỗi thuần narrative chuyển sang contract depth/append, không gọi generic patch workflow. Đối với lỗi hỗn hợp, giữ schema tổng quát hiện hữu và kiểm tra từng thao tác độc lập/nhóm phụ thuộc; loại target sai, duplicate; không chấp nhận relabel prompt để tránh test. Chỉ commit khi không phát sinh nhóm lỗi và có tiến triển theo diagnostics. |
| 11 | `current_completion.py`, `editorial_convergence.py`, `main.py` | Mở admission cho deficit lớn nếu chỉ thiếu độ sâu, đã có nội dung thực chất và có tiến triển. Ước lượng thời gian còn thiếu; giữ các điều kiện score/duplicate/fabrication và final review. |
| 12–13 | `ai.py` | Đánh giá lại thứ tự model sau mỗi thất bại. Khi còn wave retry, cân nhắc đợi model đã phản hồi thành công nếu chi phí thấp hơn khám phá fallback. Giới hạn timeout ở stage nhỏ/model chưa có thành công; ngắt sớm model có hai lỗi kéo dài. Tôn trọng rate window, Retry-After, daily/shared block, deadline và wait capacity. Không sửa allowlist/RPD/RPM/TPM. |
| 14 | `main.py`, `editorial_convergence.py` | Khi chạm research limit mà còn slot manuscript, ứng viên mới và đủ runway, mở thêm tối đa 2 ứng viên mỗi đợt; vẫn qua work_admission và quota thực tế. Mặc định dự trù 600 giây khi chưa quan sát ứng viên đến review; 420–900 giây theo median quan sát nếu có. |
| 15 | `integrity.py`, `access_repair.md` | Repair theo target block của editorial plan; giữ findings và nội dung ngoài phạm vi. Revalidate và chỉ nhận khi giảm xung đột; nếu bằng chứng không đủ thì reject. |
| 17 | report, completion admission | Phân biệt lỗi record, lỗi Blueprint, lỗi local, provider failure, scope activation và cost decisions bằng các record chẩn đoán. Chưa thay toàn bộ hệ thống error strings bằng một enum chung; giữ tương thích report cũ. |
| 18 | `lifecycle.py`, `editorial.py` | Ghi digest ở history mới; human verdict chỉ qua thao tác tường minh, giữ lịch sử và quota. Bài có RSS observed vẫn dedup dù sau đó bị rút/reject. Không tự thay đổi state production. |
| 19–20 | tests, existing release gates | Fixture thực tế run v333; unit/contract tests và tích hợp có lỗi xen kẽ, giữ nguyên negative Excelsior v332 và test sửa artifact sau duyệt. |

## 3. Chính sách convergence

Planner không sửa điểm số hay quyết định chất lượng. Tại mỗi lần sửa, ràng buộc đầu vào là bài hiện tại + nguồn hiện tại + target cụ thể. Đo lỗi trước/sau bằng validator; không chấp nhận thao tác độc lập nếu không giảm deficit hoặc lỗi theo chính sách hiện có, và không làm mất thuật ngữ kiến thức đã bao phủ. Digest + strategy + target bảo vệ khỏi lặp lại yêu cầu tương đương. Bản sửa ngữ nghĩa mới vẫn phải chạy các gate theo digest mới; kiểm tra từ khóa và độ dài không phải bằng chứng entailment.

Đối với hai bản thảo trong run v333, dữ liệu kết thúc 929/1500 và 976/1500 cho thấy tập trung chỉ section 4 không thể xử lý tổng thiếu hụt. Planner kiểm thử trực tiếp trên các measurement này: chọn nhiều section, phân bổ số đơn vị prose tối thiểu, giữ floor đoạn phát triển; admission xem xét tiến triển (1401 -> 690; 986 -> 594). Đây là kế hoạch sửa khả thi, không phải bản thảo đã được tái tạo hoặc kết quả production.

## 4. Triển khai

Giải nén overlay tại root của repository, ghi đè README, docs, prompts, src, tests. Không xóa cấu hình, workflow, state, output, rejected hoặc reports. Kiểm tra `AI_TREND_EXPECTED_VERSION` nếu repository/workflow đang đặt biến đó (giá trị cần trùng `3.3.4`). Chạy Validate project (no Gemini quota), rồi discovery-only và full với max_articles=1, để trống category/product/topic nếu mục tiêu là quét mới toàn bộ nguồn. Dùng cơ chế Free Tier và Secrets hiện hành; không đưa key vào ZIP. Không cần cài đặt local.

## 5. Human review tùy chọn

Chỉ áp dụng quyết định đã được người biên tập xác nhận đối với artifact có machine-reviewed history. JSON decision gồm `topic_id`, `article_digest`, `verdict` (approved/rejected/withdrawn), `reason`. Trong môi trường repository được phép ghi state, dùng `python -m src.lifecycle --root . --decision-file <file.json>` để kiểm tra không ghi. Thêm `--apply` khi đã xác nhận và không có run khác đang ghi state; commit state theo quy trình repository hiện có. Không tự publish, không tự tạo URL; RSS observation là trạng thái khác. Không áp dụng sẵn cho Excelsior hoặc các bài cũ. Không thêm workflow hoặc lịch chạy mới.

## 6. Dữ liệu cần QA ở lần chạy tiếp theo

Report `knowledge_scope`, `knowledge_maps`, `knowledge_record_repairs`, `blueprint_repairs`, `drafting_failures`, `depth_completion_attempts`, `prose_append_repairs`, `convergence_skips`, `completion_admission_rejections`, `candidate_budget_reallocations`, `provider_cost_decisions`, `model_attempts`, `generation_metrics`, `ready_output_paths`. Bản ghi có thể không xuất hiện nếu không xảy ra sự kiện tương ứng. Kiểm tra source coverage, chất lượng nội dung thực tế và cả article.md/article.html, không dựa duy nhất vào score hoặc machine accepted. Human approval độc lập trước Blogger.

## 7. Giới hạn và quyết định thiết kế

- Không có full rejected manuscript/source snapshot/checkpoint của hai bài v333. Regression sử dụng phép đo/lỗi production có thật và phản hồi thành công tổng hợp, không tuyên bố tái hiện từng câu/patch thật.
- Reverse map vẫn áp dụng theo profile và độ dài nguồn chính của v333; nguồn ngắn và nguồn phụ dùng research/claim/final review hiện có. Global map lỗi trùng requirement/thiếu core explanations sau merge vẫn fail closed; không tự động bỏ kiến thức để pass. Không coi việc chọn đúng ID là kiểm chứng ngữ nghĩa.
- Typed repair đã áp dụng ở các đường lỗi ưu tiên; generic patch vẫn cần cho lỗi hỗn hợp và vẫn phải qua toàn bộ local/final validators. Chính sách dùng chung chưa thay thế mọi mô-đun recovery lịch sử.
- Model routing là heuristic từ quan sát tại run, giới hạn timeout SDK chưa được kiểm chứng live ở đây; không đảm bảo Gemini sẽ luôn đáp ứng hoặc một bài sẽ luôn được tạo. Không có credential hoặc quyền thực thi GitHub Actions production trong công việc này.
- Không đưa trạng thái published từ nhận định QA; mọi quyết định human review phải được cung cấp tường minh. Không chỉnh sửa state JSON thực tế.
