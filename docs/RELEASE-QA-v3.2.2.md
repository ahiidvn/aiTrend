# v3.2.2 — Technical & Editorial Release QA

## Mục tiêu và phạm vi

Nâng cấp v3.2.1 theo 12 vấn đề được QA phát hiện ở bài DiodeBug-core. Bài cũ không được phục hồi hoặc tự động duyệt lại. Dùng lỗi quan sát được làm ca hồi quy để cải thiện bài mới. Không hạ ngưỡng điểm, bỏ kiểm chứng nguồn, bật fallback trả phí hay tự đăng Blogger.

| QA | Thay đổi | Mức kiểm chứng |
|---|---|---|
| BUG-001 | `technical_qa.py`: so sánh toàn bộ invocation với một ví dụ nguồn nguyên vẹn; không hợp nhất tập flags. `source_context.py`: chuyển cả ví dụ CLI và giới hạn tương thích tới reviewer. | Tĩnh, có ca hồi quy tổ hợp tham số sai; không thực thi sản phẩm. |
| BUG-002 | Nhận diện theo nội dung, chuẩn hóa nhãn CLI, phân biệt code/prompt/action; chặn CLI/code ở prompt trial. | Tĩnh, có test sửa bước và giữ prompt thật. |
| BUG-003 | Phát hiện placeholder dạng angle/bracket và kiểm tra Bash parse-only; không thực thi code, không suy diễn hỗ trợ shell khác. | Tĩnh, có test placeholder và lệnh nối chuỗi. |
| BUG-004 | Research/writer yêu cầu điều kiện, cài đặt, input, cách chạy, kết quả mong đợi, cách xử lý lỗi. Reader journey là tiêu chí nghiệm thu không bù trừ. | Ngữ nghĩa; chưa cài đặt công cụ thật. |
| BUG-005 | Reviewer nhận các đoạn liên quan bảo mật/dữ liệu/chi phí; phải phân biệt local, remote, credential, retention và cleanup. | Ngữ nghĩa dựa trên nguồn, không xác nhận chính sách bên thứ ba. |
| BUG-006 | Thu thập tài liệu liên kết cùng repository, chuyển giới hạn/điều kiện tương thích tới brief/QA; kiểm tra phạm vi tiêu đề và tính năng. | Thu thập có giới hạn; cùng publisher không phải đối chiếu độc lập. |
| BUG-007 | Yêu cầu tình huống kiểm chứng, expected/actual tách biệt, điều kiện dừng và nghiệm thu; không dùng log giả làm bằng chứng. | Ngữ nghĩa, giữ prompt trials và các quy tắc v3.2.1. |
| BUG-008 | Luận đề, quan điểm có điều kiện, văn phong Việt tự nhiên, không giả trải nghiệm. | Ngữ nghĩa; cần người đọc đánh giá bài thật. |
| BUG-009 | Khung từng mục có câu hỏi/đóng góp riêng, reviewer phát hiện lặp ý và văn mẫu, giữ các kiểm tra overlap/depth hiện có. | Kết hợp bộ đếm/overlap và ngữ nghĩa. |
| BUG-010 | Đóng góp biên tập riêng: cơ chế, trade-off, lựa chọn thay thế và lý do; không chỉ diễn giải README. | Ngữ nghĩa; không phải dịch vụ kiểm tra đạo văn toàn Internet. |
| BUG-011 | `editorial_discovery_class` phân biệt hot_trend, current_interest, new_discovery, recent_activity, useful_tool, evergreen, unconfirmed. | Tín hiệu quan sát từ lượt quét, không phải số liệu volume tìm kiếm. |
| BUG-012 | `scope_and_title` bắt buộc trong release QA; tiêu đề và SEO phải khớp phạm vi được chứng minh. | Ngữ nghĩa dựa trên bài và nguồn. |

## Flow mặc định

Fresh discovery + RSS dedup → xếp hạng tín hiệu hiện tại → chọn ứng viên → đọc bằng chứng và tài liệu bổ sung → research brief/prewrite → blueprint → viết từng nhóm mục → kiểm tra tĩnh và sửa cục bộ → review chất lượng tích hợp sáu quyết định release QA → integrity và prompt trials theo flow hiện có → kiểm tra digest, duplicate và render trước xuất. Nếu phát hiện lỗi, sửa đúng block trong cùng lượt chạy và kiểm tra lại điều kiện cuối. Không dùng checkpoint cũ để viết tiếp khi fresh_only. Không bảo đảm luôn có bài nếu thiếu nguồn hoặc chất lượng không đạt.

## Implementation contracts

- `technical_qa.py`: documentary invocation matching is deliberately conservative. Full token equality (after shell tokenization) is not a formal proof of parser compatibility or runtime behavior. A valid customized path or optional flag set may be rejected if no matching example is collected. Generic shell operations and complex wrappers/expansions are not fully semantically validated. Syntax parsing is Bash only, time/input bounded, no startup scripts, no execution.
- `project_docs.py`: follow explicitly linked same-repository GitHub blob docs/config/selected CLI source, within the existing network policy and source cap, at most 2 additional fetch attempts per candidate. No shell execution, no model-provided fetch targets. Missing/unextractable documents are logged; no guaranteed coverage of full repository or CLI parser.
- `release_qa.py` and `schemas.ReleaseReview`: six named decisions with a block ID and substantive reason. Required for fresh/deep/adaptive. Failing or malformed decision fails gate even when score is 100. This extends the existing review payload, not a new mandatory model call. Legacy policy remains available for compatibility; do not select it for fresh-only production.
- Existing exact claim-source excerpt integrity, evidence overlap and prompt tests still apply. Runtime trial is only a model text test or explicitly untested external task. Release QA is semantic evaluation by Gemini, not independent human testing.
- Reports preserve static command evidence/syntax scope, project document fetch status, `publication_qa` decisions, and article digests. Ready metadata exposes `publication_qa_passed` and discovery classification. `research.json` and `quality-report.json` are internal; only the references list is rendered at article end.
- Hot classification thresholds are conservative operational heuristics selected for this release (e.g. HN score >=30 or comments >=10, recent repo star growth >=20 and >=2/hour with absolute or proportional growth threshold). Do not interpret them as proof of broad public popularity. No required output count if a candidate fails evidence/QA.

## Deployment

Overlay complete ZIP into existing repository, commit all new files. Preserve production config, secrets, quota/state, output, reports, rejected, and workflows. Set optional `AI_TREND_EXPECTED_VERSION: "3.2.2"` in existing job. Validate first, then fresh discovery-only or full with filters empty and max_articles=1. Keep `editorial_run_policy: fresh_only`, `editorial_depth_profile: deep`, `prompt_format_policy: adaptive`, `draft_generation_policy: section_first`.

## Acceptance in production

Inspect a real new output with `application_version=3.2.2`, at least one `ready_output_paths`, final digest matching quality/integrity review, six passing decisions, no unresolved command errors, references only at end, usable MD/HTML and a human spot-check against actual product docs. Verify real installation/examples only in an appropriate controlled environment, using public/synthetic inputs and without sharing secrets. See QA report for offline scope and remaining limits.
