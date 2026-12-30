# AI Trend & Blog Intelligence v3.2.7
## Evidence Integrity & Resilient Execution

### 1. Input và phạm vi

Nâng cấp source overlay v3.2.6 dựa trên báo cáo QA run `52775535489-1`, commit `a44f400130b5692a679fced30b4206e6a4ff4d07`, state cùng run. Run cũ: DEFERRED; 656,15s/2.220s; 35 calls, 17 thành công; 335.835 tokens; 1 manuscript; 11/13 units, 0/8 gates, không có SEO profile hay bài ready. Không có full original draft, evidence snapshot hay raw API responses của run này; fixture chỉ lưu các trích đoạn và số liệu thực tế cần hồi quy. Không suy ra mọi claim trong bài cũ là sai.

Gói overlay giữ nguyên production settings, models allowlist, Free Tier rate limits, workflows, quota/state/history, duplicate index và secrets. `fresh_only` vẫn chỉ phát hiện, nghiên cứu, viết mới từ nguồn lượt quét hiện tại. API recovery và response cache chỉ trong lần chạy. Không tự động xuất bản Blogger, không tự phê duyệt thay người dùng. Các ngưỡng 90/100, accuracy 18, sources/depth/utility 12, originality/SEO/Vietnamese 8, formatting 4 và toàn bộ mandatory gates được giữ nguyên.

### 2. Đối chiếu yêu cầu DEV

| ID | Thay đổi đã thực hiện | Kiểm soát/giới hạn |
|---|---|---|
| 01–02 | `src/ai.py`: bounded deadline recovery epochs; giữ lời gọi và các records đã chấp nhận ở stage hiện tại. | 3 vòng bổ sung nếu retry thường được bật; tổng thời gian chờ bổ sung có giới hạn 360s, chừa 90s trước deadline; từng lần chờ có cap theo config. Không khôi phục bản nháp qua run khác. |
| 03 | `availability`, `next_available_delay`, `routed_models`: lọc availability trước xếp hạng; thống kê transport, task family, record contract; model quan sát có thành công được ưu tiên hơn thăm dò. | Vẫn cho phép model khác trong allowlist; skip daily, permanent và shared rate. Không xem transport success là chất lượng nội dung. |
| 04–05 | `claim_evidence.py`, `research.py`, `evidence_release.py`, `strict_release.py`: exact spans, typed quantity mismatches, giá input/output, token denominator, elapsed time vs labor time; source coverage thấy các cặp claim/quote đã giải ID. | Kiểm tra cục bộ loại một số mapping sai, không chứng minh toàn bộ entailment; reviewer vẫn đánh giá điều kiện, comparator, phạm vi, đơn vị và phủ định. |
| 06–07 | `ClaimAnchorResponse` và prompt riêng: yêu cầu sửa đúng claim, chọn ID nguồn đã có, validate lại nguyên văn/đại lượng/hành động. Không sửa manuscript; chỉ khôi phục hồ sơ sai. | Không retry nhằm biến verdict negative thành positive; duplicate/foreign negative vẫn chặn. Tối đa sáu claim mục tiêu mỗi lần phục hồi unit, mỗi request tối đa hai. |
| 08 | `record_deferral` phân biệt provider/runtime/quota/config; ghi stage, lỗi, partial audit và score đúng digest nếu có. | Nếu chưa được review, score null; không gán quality rejected hoặc ready giả. |
| 09 | Capability taxonomy: edit, split, export + file format, generate, send, calendar. | Các hành động khác và ngữ nghĩa vẫn cần reviewer. Không coi keyword khớp là quyền thực thi. |
| 10 | `OutputTruncated` cho final_review và risk; tách risk record, tiếp tục tách quality scores/publication QA nếu core còn quá lớn. | Mỗi reviewer tổng thể vẫn nhận toàn bộ bài; kiểm tra lại tất cả 6 publication QA và hồ sơ rủi ro. Không chọn điểm cao hơn từ nhiều response. |
| 11–12 | Context theo unit/claim/risk, đoạn nguồn chính xác và điều kiện; hạn chế optional anchor registry; không lặp lại bảng depth không cần thiết; ràng buộc output token theo batch. | Holistic gates vẫn đọc cả manuscript và dossier; khi vượt cap có fallback bounded_data hoặc fail closed. Giảm payload thực tế cần đo ở run mới. |
| 13 | `editorial_feasibility`: hỗ trợ nguồn, mức độ phức tạp recap, numeric/restriction cues, số bài liên quan; cộng tối đa 6 điểm vào thứ tự thực thi trong cùng signal band. | Chỉ scheduling, không thay đổi score chuẩn hay eligibility. Không đẩy evergreen lên trước hot trend. |
| 14 | Prewrite novelty so sánh bài đã đăng trước khi viết nếu phát hiện related posts. | Dữ liệu blog cũ chỉ để so sánh, không phải nguồn cho chủ đề mới. Phạm vi feed/sitemap vẫn giới hạn. |
| 15 | Nguồn GitHub discovery lỗi có thể dùng HN channel đã bật, query theo category, tối đa 3 nhóm; nguồn hỗ trợ Search chỉ seed khi chủ đề thực sự liên quan AI Mode/Search. | Không truy cập lại URL bị robots cấm qua proxy; lỗi ban đầu vẫn ghi nhận; chỉ nhận nguồn mới qua kiểm tra chuẩn. |
| 16 | `record_deferral`, `latest_quality_reviews`, `current_review_digests`, `audit_interruptions`, `candidate_budget` cập nhật cả khi exception. | Báo score null nếu chưa có score đúng bản; lỗi rõ trong progress. |
| 17 | `tests/fixtures/incidents/v326-run-52775535489-1.json` + `tests/test_resilient_evidence_v327.py`. | Replay shape và quote thực tế + simulated provider responses; không phải replay toàn bộ tài liệu gốc. |
| 18 | `src/qa_acceptance.py` kiểm tra report full, file ready, số lượng, version, floors, audit coverage, lifecycle, digest. | Live Gemini/GitHub Actions chưa chạy tại môi trường DEV này; cần thực hiện trong repo thật. Validator không xác nhận sự thật bên ngoài hoặc chứng minh run không bị giả mạo. |
| 19 | `generation_metrics.stage_costs`, recovery wait, provider failed seconds, token per ready; reported_tokens cho từng response mới. | Token khi provider không trả usage không thể đo, không nội suy giả. Không tính cost bằng tiền khi chưa xác định giá/usage. |
| 20 | `drafting_contracts`: developed vs slot target, global deficit; `editorial_progress` ghi last stage/score/errors. | Slot length là mục tiêu biên tập khi global depth đã đạt; giữ toàn bộ cổng chiều sâu và tiêu chí biên tập. |

### 3. Cơ chế thực thi

1. Thu thập nguồn mới, đồng bộ chỉ mục Blogger, đánh giá chất lượng nguồn. Xếp hạng signal band và scheduling feasibility; nếu GitHub discovery lỗi, có thể dùng nguồn khác đã cấu hình.
2. Research brief xác minh excerpt và quantity, prewrite audit và related novelty khi cần. Không bắt đầu draft nếu prewrite còn lỗi chặn.
3. Section-first tạo và hoàn thiện manuscript. Đánh giá quality + publication + risk; chia response khi quá dài, không chia đánh giá tổng thể thành các phần mất ngữ cảnh.
4. Strict Release giữ nguyên 4 nhóm hợp đồng độc lập. Unit batches dùng targeted context; chỉ repair claim có record defect trong điều kiện hẹp. Không tự chọn đoạn chứa số rồi tuyên bố supported; yêu cầu reviewer lựa chọn và giải thích. Gate source_coverage xem các resolved claim pairs, cả bài và evidence.
5. Prompt trials, Final Integrity và atomic export đều giữ ràng buộc version/digest, scope, độ sâu, chất lượng, originality. Mọi thay đổi manuscript phải kiểm duyệt bản mới. Ready export chỉ tạo `article.md`, `article.html`, evidence/research/quality metadata sau các cổng bắt buộc.
6. Khi provider tạm thời gián đoạn, cùng stage được thử lại có giới hạn. Nếu vẫn thất bại, record deferral; chỉ cân nhắc tối đa một ứng viên khác cùng lượt scan nếu còn ngân sách, còn candidate budget, không có shared rate block và model có thể khả dụng. Không quay lại topic từ state cũ.

### 4. Regression anchor case

Incident `section_2:2`: claim nêu 15 phút và 370 giờ công kỹ sư; excerpt được giữ lại chỉ nói về rollout cho approved partners. Trước đây match nguồn/anchor vẫn được giữ supported. Validator mới bắt `CLAIM_QUANTITY_ANCHOR` cho hai đại lượng không có trong excerpt. Nếu dossier có nguồn chính xác, reviewer được yêu cầu kiểm chứng lại claim đó; nếu không thì sửa/bỏ nhận định hoặc không duyệt bài. Đoạn đối chứng trong test là synthetic, không phải xác nhận số liệu của nhà cung cấp.

Case Nano Banana: object-level editing không suy ra split layers; split layers + transparent backgrounds không suy ra SVG export. Việc phân loại hành động giảm false positive READ_TO_WRITE nhưng không bỏ kiểm chứng khả năng thực hiện.

### 5. Nghiệm thu production

- Commit overlay vào root repo, không thay state hay model settings. Chạy Validate project (no Gemini quota), sau đó `full` với max_articles=1, category/product/topic để trống. Nếu có version guard, cập nhật `AI_TREND_EXPECTED_VERSION=3.2.7` trong cấu hình CI của chính bạn.
- Xác nhận `application_version`, commit SHA, `fresh_only`, `pending_topics=0`, không có resumed checkpoint. Xem report JSON mới; kiểm tra `.generation_metrics`, `.candidate_deferrals`, `.model_routing`, `.recovery_retries`, `.strict_release_audits`, `.integrity_reviews`, `.ready_output_paths`.
- Nếu có ready article, chạy `python -m src.qa_acceptance reports/<run-id>.json` trong root repo cùng output. Sau đó đọc bài + source và duyệt thủ công trước đăng. Không dùng báo cáo run khác hoặc checkpoint để nghiệm thu.
- Nếu không có bài ready, validator phải exit 1 và báo lỗi. Gửi lại report, state và (nếu được phép) evidence snapshot + strict_release_result + best_revision của run mới để tiếp tục QA. Không xóa quota/history, không retry vô hạn, không giảm chất lượng.

### 6. Giới hạn và lựa chọn kỹ thuật

Scheduler vẫn có thể kết thúc DEFERRED nếu provider outage dài hơn ngân sách; không bảo đảm Free Tier luôn khả dụng. Model settings và giới hạn của provider do người vận hành duy trì. Numeric/action validators chỉ kiểm tra một số loại claim và wording nhận dạng được, không chứng minh mọi factual assertion đúng. Các trường hợp comparator, hướng tăng/giảm, điều kiện, version, privacy, giá/billing và khác biệt ngôn ngữ vẫn phải qua review độc lập và duyệt người. Tối ưu payload/chi phí là thiết kế và được test theo fixture, không phải benchmark live; không hứa tỷ lệ thành công cụ thể. HN fallback không bảo đảm tìm đủ nguồn và không khôi phục các website bị robots exclusion. Không thực hiện production workflow hoặc gửi dữ liệu tới Gemini từ môi trường DEV.
