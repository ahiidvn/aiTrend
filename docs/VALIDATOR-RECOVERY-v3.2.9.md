# Validator Accuracy & Release Recovery — v3.2.9

## Phạm vi

Nâng cấp mã nguồn từ bản v3.2.8 (ZIP SHA-256 `99d99d3462e1faa35a5ff4b65c4a81c740d4350577e8a76f3b1ba35be40dc91e`). Cơ sở: report run `52887394038-1`, ngày 31/12/2026, 6 bản thảo, 164 request, 1.860.852 token, 0 ready. Ba bài 94–96 điểm vẫn bị loại. Không thay thế hệ thống chấm điểm bằng retry chọn kết quả tốt nhất. Không sửa config sản xuất, state, quota, workflows, secrets, dữ liệu đã đăng hay output.

## Thay đổi theo QA backlog

| Yêu cầu | Triển khai | Phạm vi còn giới hạn |
|---|---|---|
| DEV-01 Publication QA Record Recovery | `release_recovery.py`, `release_qa.py`, `main.evaluate`; hai vòng, lô 3 rồi 1, block ID thật, giữ scores và record tốt, chặn negative conflict. Cache riêng cùng run trên dossier/article/plan/brief. | Reviewer vẫn phải đưa ra quyết định và lý do thực sự; record thiếu không thành PASS. Nếu provider ngắt giữa quá trình sửa, không tự giả định phần chưa xác minh. |
| DEV-02 CLI Grammar-aware Recognition | `technical_qa.py`: grammar theo executable, operand và subcommand, đặc biệt Docker volume/network/container/compose và lệnh filesystem. | Nhận diện không phải kiểm chứng thực thi. Không phải parser đầy đủ mọi shell/CLI. |
| DEV-03 Context-aware Action Validation | `claim_evidence.py`, `strict_release.py`: tách user-invoked setup với product write, hẹp cue tiếng Việt, kiểm tra operation/statement class và source. | Heuristic, không chứng minh semantic entailment, không suy ra mọi tính năng từ cài đặt. |
| DEV-04 Atomic Claim Mapping & Duplicate Recovery | Giữ lỗi duplicate; cung cấp exact previous invalid record và hướng dẫn tách mệnh đề nguyên văn, chỉ sửa claim/đơn vị lỗi; kiểm chứng lại coverage. | Cần model tách claim chính xác, không tự chia câu rồi gán cùng nguồn. |
| DEV-05 Deterministic Gate Anchor Registry | `audit_anchors.prepare_gate_choices`: ID từ exact block text, ưu tiên kết quả/validation/handoff cho practical_validation, binding theo block. | Có thể dùng exact quotation nếu registry không đủ ngân sách; anchor tồn tại không chứng minh gate pass. |
| DEV-06 SEO Entity Registry & Targeted Recovery | `seo_subject_context`, `SEOEntityResponse`: ID literal, báo index/value lỗi, sửa đúng slot và giữ các trường SEO khác; giữ partial profile cho retry cùng digest. | Registry có giới hạn; model phải chọn thực thể liên quan; không suy ra search volume. |
| DEV-07 Context-aware URL/Command | `editorial.workflow_format_reason`, `_code_urls_allowed`; kiểm tra URL literal từ evidence, loopback chỉ hiển thị, `technical_qa.remote_shell_download` chặn kiểu thực thi trực tiếp script từ mạng. | Không mở whitelist theo domain, không tải script, không chứng nhận mọi command an toàn; regex không bao phủ mọi kiểu remote execution. |
| DEV-08 Current-run Completion Queue | `current_completion.py`, `main.pipeline`: snapshot memory, xếp ưu tiên lỗi Publication QA, audit-only, local gần hoàn tất, content ít lỗi; tối đa 3, 1/topic, ngưỡng thời gian 180s, cap 480s/candidate. | Chạy sau vòng fresh trong ngân sách chung; không cứu ứng viên bị ngắt trước lúc có kết quả rejected. Không bảo đảm luôn đủ quota hoặc thời gian. |
| DEV-09 Separate Audit vs Content | `audit_incomplete`, structured audit error codes; semantic repair chỉ khi có target nội dung thật; lỗi contract vẫn chặn. | Negative độc lập không bị bỏ; lỗi anchor không tự chứng minh claim đúng. |
| DEV-10 Stable Section Slot IDs | `drafting.restore_missing_slots`, `drafting_slots`, `section_slot_contract`, targeted DraftSingle insert. | Chỉ phục hồi slot bắt buộc còn thiếu khi heading/order khớp blueprint hiện tại; không áp dụng cho mọi optional section. |
| DEV-11 Semantic Patch Transaction | Feedback exact introduced errors/locations và previous failed attempt; rollback bản vá không tiến bộ hoặc sinh lỗi mới. | Không tự động sửa nhận định sai hoặc bảo đảm mọi bản vá hội tụ. |
| DEV-12 Digest-bound Incremental Audit | Same-run exact records; per-unit fingerprint của unit text + mapped claims + topic/brief/evidence/policy. Changed article reruns holistic gates, feature, SEO and final integrity. | Unit-local reuse không phải kiểm duyệt toàn bài; final digest phải khớp, không dùng report/cache từ run cũ. |
| DEV-13 Grounded Command Catalog | Tìm logical lines và Markdown code span/fence của nguồn hiện tại; full token match cho lệnh đặc thù. | Không ghép option từ ví dụ khác nhau; không có bằng chứng thì vẫn chặn. |
| DEV-14 Structured Validator Locations | `publication_checks.locations`, `format_locations`, `strict_release.unresolved_records`, SEO index/value và semantic patch introduced locations. | Một số lỗi tổng thể vẫn không gán được 1 block, không gán vị trí tùy tiện. |
| DEV-15 Incident Replay & Live Acceptance | Fixture trích report thật, unit/contract tests, pipeline mock và acceptance validator. | Không có API key hoặc repository Actions thật; live acceptance chưa thực hiện. |

## Luồng phục hồi

1. Fresh discovery -> research -> blueprint/section drafting -> local preflight.
2. Nếu sai local format/command/slot, sửa đúng trường/slot và kiểm tra lại. Không hạ minimum depth.
3. Quality Review. Nếu record Publication QA sai, sửa đúng tiêu chí; không sửa văn bản vì sai ID. Lưu core theo digest hiện tại. Điểm và negative verdict phải giữ nguyên.
4. Strict Audit. Unit/Gate/Feature/SEO là schema riêng. Giữ các record đã hợp lệ, chỉ sửa phần còn thiếu/sai; duplicate claim vẫn cần mapping mệnh đề. Đánh giá tiêu cực trên unit text không đổi không bị thay bằng kết quả dương thuận tiện hơn.
5. Nếu có content defect, semantic patch theo block; bản thảo thay đổi phải qua local checks, chấm điểm và holistic gates mới. Unit cũ chỉ được dùng lại nếu fingerprint đầy đủ không đổi; Final Integrity trên đúng manuscript cuối luôn bắt buộc.
6. Khi ứng viên rejected nhưng gần đạt, lưu hồ sơ rejected và snapshot trong RAM của process. Khi vòng fresh kết thúc, lấy ứng viên ưu tiên trong ngân sách còn lại; không tăng số nghiên cứu/bản thảo mới và không nạp prior-run data. Ghi rõ offered/admitted/finished/closed. Nếu vẫn lỗi thì giữ rejected.
7. Chỉ export ready nếu mọi gate, score, risk, novelty, prompt trial và integrity đáp ứng. Bài ready là machine-accepted, human approval pending; không tự đăng Blogger.

## Bảo toàn chính sách

90/100 và điểm sàn accuracy 18, source/depth/utility 12, originality/SEO/Vietnamese 8, formatting 4; giữ 8 mandatory gates, toàn bộ strict checks, depth, overlap, citation, risk, novelty, prompt trials và final integrity. Không thay lịch chạy, model allowlist/rate limits hoặc quota. Giữ fresh-only: RAM và partial records chỉ tồn tại trong run hiện tại, không phục hồi bản thảo từ run cũ; state lịch sử/quota giữ nguyên. URL code không được tự động fetch/execute. Chỉ kiểm tra Bash parse khi phù hợp.

## Triển khai và nghiệm thu

Giải nén overlay vào root repo; commit/push. Nếu đang dùng version guard, cập nhật `AI_TREND_EXPECTED_VERSION: "3.2.9"`. Chạy Validate project (không tốn Gemini quota); sau đó full, max_articles=1, không lọc topic/product/category. Không reset state. Chạy `python -m src.qa_acceptance reports/<run-id>.json` ở root sau khi có report và toàn bộ output mới. Kiểm tra `git_sha`, `application_version`, `ready_output_paths`, `generated_articles`, digest, `current_run_recovery`, `publication_record_recovery` và `strict_release_audits`. Bản rejected hay checkpoint không phải bài ready. Nghiệm thu live cần report thực, article.md, article.html, metadata.json, quality-report.json và evidence-snapshot.json; cần duyệt độc lập nội dung trước đăng. Không có cam kết luôn có bài nếu nguồn, API, ngân sách hoặc chất lượng không đáp ứng.
