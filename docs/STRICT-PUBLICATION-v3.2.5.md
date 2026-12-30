# AI Trend & Blog Intelligence v3.2.5 — Strict Publication Assurance

## 1. Mục tiêu và giới hạn

Mục tiêu là không chấp nhận bài không đạt tiêu chuẩn, đồng thời tăng tỷ lệ bài đạt bằng nghiên cứu tốt hơn, sửa chính xác và thử ứng viên mới trong cùng lượt quét. Không hạ ngưỡng để có output. Không tự đăng Blogger. `ready` / `machine_accepted` chỉ có nghĩa ứng viên vượt qua gate máy; tác giả còn phải duyệt nội dung, kiểm tra tính năng thực tế nếu cần, và xác nhận xuất bản riêng. Không có cam kết tuyệt đối rằng AI có thể xác minh mọi dữ kiện trên thế giới hoặc rằng mỗi lần chạy đều có bài.

Nguồn nâng cấp: overlay v3.2.4 đã khôi phục từ Library. Bài `article(5).md` được lưu nguyên văn tại `tests/fixtures/incidents/v324-article.md`. Report 52702105041-1 và state trước đó thuộc phiên bản/lượt chạy trước, không phải bằng chứng nội bộ của bài v3.2.4 này. Không có snapshot nguồn và report đầy đủ của lần tạo bài này; chỉ chẩn đoán nguyên nhân từ mã và artifact. Không tái tạo giả kết quả API của lượt đó.

## 2. Nguyên nhân gốc xác nhận từ mã

- Publication QA trước đây kiểm một số tiêu chí tổng quát và risk inventory nhận diện bằng heuristic; integrity chủ yếu bắt đầu từ claim do writer khai báo. Nhận định không được writer khai báo có thể lọt nếu regex không bắt được.
- `risk_review_passed` từng được suy ra từ sự hiện diện của Publication QA thay vì kiểm lại các quyết định rủi ro; `last_verified_at` dùng thời điểm tạo metadata. Cờ true không phản ánh đủ phạm vi kiểm tra.
- Bộ lọc supplemental docs không bao quát đường dẫn Help Center `/answer/` cùng tham số ngôn ngữ. Một bài thông báo nhiều tính năng có thể thiếu tài liệu giới hạn từng tính năng.
- Gợi ý bài liên quan từ URL/RSS có thể được dùng trực tiếp, tạo anchor bằng slug, không xác minh title/body/redirect của bài thật.
- Topic ban đầu lấy tên nguồn làm product, chưa có các nhóm semantic/long-tail keyword. Một bài mới được đăng không tự động chứng minh một feature release mới hoặc trend.

Tài liệu chính thức đã đối chiếu khi thiết kế: bài thông báo https://blog.google/products-and-platforms/products/search/new-years-resolutions-tips-2027/ ; AI Mode https://support.google.com/websearch/answer/16011537?hl=en ; Personal Intelligence https://support.google.com/websearch/answer/16859283?hl=en ; Canvas https://support.google.com/websearch/answer/16562967?hl=en ; connected apps https://support.google.com/websearch/answer/17265703?hl=en . Nội dung trang có thể thay đổi; ứng dụng fetch lại trong lượt quét, không hardcode phạm vi khả dụng làm dữ kiện. Nguồn hỗ trợ cùng nhà cung cấp không được tính là nhiều bằng chứng độc lập.

## 3. Thiết kế thực thi

```
Fresh discovery -> chống trùng -> dossier + official support docs
 -> research brief + editorial plan -> draft từng section -> sửa lỗi cục bộ
 -> quality score + dimension floors + publication/risk/related gates
 -> independent strict release audit (actual manuscript units + whole article)
 -> prompt trials / documented manual verification -> final integrity
 -> export revalidation of exact digest + HTML equivalence/sanitization
 -> machine_accepted / awaiting_human_review
```

Bất kỳ lỗi bắt buộc nào: sửa đúng vị trí nếu có thể và đánh giá lại; không được ép PASS. Thiếu nguồn thì thu thập ở nghiên cứu, thu hẹp phát biểu, thay đổi hướng dẫn hoặc bỏ chủ đề nếu không đủ bằng chứng. Khi hết ngân sách, giữ checkpoint/rejected để xem xét, thử ứng viên dự phòng trong giới hạn và cùng chính sách. Không đọc lại bản thảo/checkpoint cũ ở lần chạy fresh. Không retry vô hạn hoặc đổi sang model trả phí. Không xuất Markdown/HTML công khai nếu thất bại. Không tự thay ngày sự kiện chưa biết thành ngày đăng nguồn.

### Strict release audit

`src/strict_release.py` và `prompts/strict_release.md` tách khỏi writer và score reviewer. Đánh số các đoạn, metadata, workflow, kết luận, giới hạn từ manuscript. Kiểm đúng ID: không thiếu/trùng, phân loại editorial/factual/mixed. Claims có trích đoạn bài và nguồn chính xác, verdict và lý do; negative/uncertain chặn xuất. Phát hiện một số câu capability không có claim, suy diễn quyền đọc thành quyền ghi hoặc tự động. Lớp regex chỉ là guard tối thiểu; reviewer phải đánh giá cả claim không match regex.

Tám nhóm gate: feature_scope, privacy, source_coverage, reader_intent, information_gain, editorial_quality, practical_validation, topic_and_seo. Chỉ privacy/feature/practical thực sự không liên quan mới có N/A; không N/A khi được trigger. Các quyết định phải có anchor thực trong bài; gate nhạy cảm có nguồn tài liệu. Hồ sơ feature riêng với Vietnam status, geography, language, account, rollout, prerequisites, data_access, alternative. Inventory tối thiểu từ điều kiện trong nguồn và tên tính năng AI Mode đã biết; reviewer bổ sung các tính năng khác. Không coi thông tin nền tảng là điều kiện của subfeature. Nguồn thiếu/không rõ phải giới hạn nhận định và đánh giá lại, không ghi điều kiện giả.

Nếu bài dài, chia unit audit; vẫn kiểm holistic trên bài đầy đủ. Không cắt bỏ đơn vị văn bản, gate hoặc verdict âm tính cho vừa payload. Lỗi gọi API/schema hoặc thiếu hồ sơ kiểm tra được ghi là audit incomplete; không biến thành PASS. Việc thêm audit có thể tiêu tốn thêm request/token Free Tier; không thay đổi allowlist hoặc rate limit.

Hồ sơ SEO độc lập có tên sản phẩm cụ thể, nhóm bài (use case, guide, explainer, release/update/trend…), semantic và long-tail keyword, related entities có căn cứ, lý do. Không cho release/update khi event date/release status không rõ. Không giả số liệu tìm kiếm. `product_id` lịch sử giữ nguyên để chống trùng; tên hiển thị từ profile đã review. Không có bảo đảm thứ hạng.

Final export kiểm lại điểm tổng và điểm sàn, mandatory verdict, integrity coverage, prompt trial records, strict record bound to article/topic/brief/evidence digest, nội dung HTML an toàn và tương đương Markdown. Rejected chỉ có draft/report/snapshot, không phát hành bài. `risk_review_passed` và `publication_qa_passed` dựa trên kiểm tra thực tế chứ không chỉ sự hiện diện của record; `last_verified_at` là thời gian strict audit. `publication_date` vẫn null đến khi có xác nhận bên ngoài; không tự coi machine acceptance là human approval. Các hash là tính nhất quán dữ liệu, không phải chữ ký chống sửa bởi quản trị viên.

### Bản Markdown và HTML

Cùng một body render, kiểm nội dung và hyperlink cho phép, xử lý nguồn tham khảo cuối bài; không đưa raw claim QA/log kỹ thuật vào bài đăng. Không lặp nhãn chưa thử prompt; vẫn nêu minh bạch rằng hướng dẫn công cụ ngoài là chưa chạy thật. Link nội bộ phải truy cập được, đúng hostname/permalink, có title/body đủ liên quan; không xác minh được thì bỏ và ghi lý do.

## 4. Ma trận DEV theo báo cáo QA

| Yêu cầu | Xử lý trong v3.2.5 |
|---|---|
| DEV-001/007/008/010 | Fail closed, cờ phán định kiểm lại, tách generation/quality/output/human/publication; giữ điểm 90 và floors, chặn full live với cấu hình yếu |
| DEV-002/004 | Kiểm từng đoạn, source/article excerpt, capability/operation và guard read-to-write/automation |
| DEV-003/005/006 | Tài liệu support/availability/privacy, hồ sơ riêng theo feature, VN scope, privacy gate và điều kiện nguồn |
| DEV-009 | Fixture bài thực v3.2.4, contract tests dương/âm, integration tests mô phỏng |
| DEV-011 | Phân loại loại bài theo bằng chứng, không dùng ngày bài nguồn thay event date |
| DEV-012/013 | Giữ detector trùng và source overlap cũ; holistic information gain và editorial quality, sửa mục có vấn đề |
| DEV-014/015 | Direct prompt guard; practical gate; phân biệt text trial với công cụ đích; không chấp nhận simulated runtime evidence |
| DEV-016/017/018 | Biên tập tiếng Việt, kiểm câu hỏi/intent, hồ sơ SEO không rỗng có grounded entities; không hứa top |
| DEV-019 | Resolve link/tên bài/nội dung thực tế, loại slug thô và ghi lý do skip |
| DEV-020/021 | HTML và Markdown từ cùng nội dung đã gate; sanitizer, text equivalence, disclosure vừa đủ |
| DEV-022 | Strict audit records, issue code/block/quote, digest, feature conditions, kiểm link, số ứng viên thử/chấp nhận |

Ma trận là phạm vi implementation, không phải chứng nhận tất cả bài tương lai. Semantic review vẫn dùng model, còn sai số; dữ kiện quyền riêng tư/điều kiện tài khoản và external runtime cần con người đối chiếu khi phê duyệt.

## 5. Triển khai và nghiệm thu

Đây là full code **overlay** của repository hiện tại: `src/`, `prompts/`, `tests/`, `docs/`, README. Không ghi đè production config/state/workflows, không chứa API key, output cũ hay report thực tế của người dùng. Giải nén vào repo v3.2.4, commit. Nếu job có `AI_TREND_EXPECTED_VERSION`, đổi giá trị thành `3.2.5`. Kiểm cấu hình `fresh_only`, `deep`, `adaptive`, `prompt_runtime_tests: true`, score >=90 và các điểm sàn không thấp hơn mặc định. Chạy workflow validate/no quota, sau đó discovery-only rồi full (max_articles=1) khi Free Tier còn quota. Không thay quota để buộc output.

Nghiệm thu bằng report đúng git_sha/version: `strict_release_audits`, `quality_gate_results`, `project_document_checks`, `internal_link_checks`, `generation_metrics`. Nếu ready, kiểm `quality-report.json`, `evidence-snapshot.json`, `metadata.json`, `prompt-test-report.json` (nếu có), `article.md`, `article.html`. Kiểm tất cả mandatory gates, scope của từng feature và nguồn hiện thời; tác giả phải phê duyệt riêng. Chỉ dùng bài đã được duyệt; không đăng bài rejected/checkpoint hoặc dựa riêng cờ true. Nếu không có ready output, xem issue code và failed_stage, không tắt gate. Đo acceptance rate của các lần chạy thực tế theo thời gian; chưa đủ dữ liệu để tuyên bố cải thiện tỷ lệ thành công.
