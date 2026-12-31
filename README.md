# AI Trend & Blog Intelligence v3.3.4 — Convergent Editorial Completion

Nghiên cứu công nghệ AI và biên tập bài tiếng Việt cho **ahi.id.vn** bằng Gemini Developer API Free Tier trên GitHub Actions. Không cần server, giao diện hay cài đặt local; không tự động đăng Blogger. Bài `ready` vẫn cần aHí kiểm tra trước khi đăng.

## Nâng cấp mã nguồn đầy đủ từ v3.3.3

Giải nén ZIP vào thư mục gốc repository hiện tại, ghi đè các file được cung cấp. Gói không chứa cấu hình sản xuất, state, output, rejected hoặc báo cáo cũ. Không xóa dữ liệu quota hay lịch sử bài đã tạo.

**Mỗi lần chạy `full` hoặc `discovery-only` là một lượt quét mới.** Mặc định `editorial_run_policy: fresh_only` (tự động bật `fresh_discovery`). Không nạp topic/URL từ `pending`, không đọc bản nháp, kết quả audit hay phản hồi Gemini từ lần chạy trước. Chỉ dữ liệu nguồn thu được trong lượt quét hiện tại được chọn làm ứng viên và bằng chứng. Một chủ đề từng thất bại có thể xuất hiện lại nếu thực sự được phát hiện và xếp hạng lại trong lần quét mới; khi đó nghiên cứu/viết lại từ đầu, không khôi phục bản nháp cũ. Mọi bài đã tạo/đã đăng vẫn phải qua chống trùng.

- Xếp hạng tín hiệu hiện tại: `current_attention`, `recent_activity`, `established`, `unconfirmed`, sau đó điểm chủ đề. Không tuyên bố có lượng tìm kiếm thực tế nếu chỉ có tín hiệu proxy. Các chủ đề evergreen có căn cứ được giữ ở hạng thấp hơn như phương án dự phòng, không giả định chúng đang hot.
- Đồng bộ RSS/Atom ahi.id.vn trước chọn chủ đề; giữ cache chỉ mục bài đã đăng và sitemap để chống trùng. Nếu feed lỗi, dùng chỉ mục cũ khi có và báo giới hạn độ phủ. Không dùng cache này làm nguồn phát hiện chủ đề mới.
- Tự thử lại lỗi Gemini, đổi model theo chính sách Free Tier và sửa đúng phần chưa đạt trong cùng lượt chạy. Không tiếp tục công việc dang dở sang lượt chạy sau. Checkpoint/rejected cũ và mới là hồ sơ để kiểm tra, không phải nguồn nội dung cho lần chạy kế tiếp.
- Giữ ngưỡng 90/100, các điểm sàn, chiều sâu, kiểm chứng dữ kiện, lập luận, thử nghiệm prompt, chống trùng và quy tắc xuất HTML. Mặc định fresh/deep/adaptive thử ba ứng viên chính, sau đó tối đa ba ứng viên dự phòng từ cùng lượt quét khi chưa đủ `max_articles`; dừng ngay khi đủ bài ready. Có thể chỉnh `completion_candidate_attempts` và `completion_fallback_candidates` theo nhu cầu. Không ép xuất bài nếu không đạt chất lượng.

### Cách chạy

Commit gói nâng cấp, chạy **Validate project (no Gemini quota)**. Chạy `discovery-only` để kiểm tra xếp hạng mà không gọi Gemini. Sau đó chạy `full`, `max_articles=1`, để trống `category`, `product`, `topic` để không giới hạn lượt quét vào chủ đề cũ. Nếu từng đặt `completion_candidate_attempts: 1`, có thể đưa về `3` để thử thêm ứng viên mới khi bài đầu thất bại.

Mặc định đã được áp dụng trong mã, không bắt buộc sửa YAML sản xuất. Nếu muốn ghi rõ chính sách, thêm vào `config/settings.yaml`:

```yaml
editorial_run_policy: fresh_only
fresh_discovery: true
editorial_depth_profile: deep
prompt_format_policy: adaptive
draft_generation_policy: section_first
completion_candidate_attempts: 3
completion_fallback_candidates: 3
```

`legacy_resume` chỉ còn là chế độ tương thích có chủ đích với các kiểm thử lịch sử; không bật cho yêu cầu fresh-only. Chính sách này khác việc khôi phục lỗi kỹ thuật trong một lần chạy.

Giữ `GEMINI_API_KEY` trong Actions Secrets; xác minh project không billing và model/rate profile theo AI Studio trước khi đặt `FREE_TIER_CONFIRMED=true`. Không fallback trả phí. Lịch chạy hiện tại và cấu hình model/quota không đổi. Chế độ `validate`, `preflight`, `dry-run`, `smoke-test` vẫn hoạt động như trước; chúng không phải lượt phát hiện chủ đề.

## v3.3.4: hoàn thiện liên thông, kiểm duyệt độc lập

- Knowledge Map chọn ID bằng chứng trong registry của request; phân loại core/context tách biệt; sửa từng record lỗi, giữ record đúng. Kiểm tra độ bao phủ nguồn dài và audit ngữ nghĩa độc lập vẫn bắt buộc.
- Blueprint thiếu section hoặc knowledge assignment được sửa đúng mục. Không còn fallback từ Blueprint lỗi sang một request viết toàn bài trong profile section-first. Không có Blueprint hợp lệ thì ghi lỗi contract và chuyển ứng viên theo chính sách hiện có.
- Lập kế hoạch thiếu hụt tổng narrative trên nhiều section, bổ sung đoạn mới hoặc sửa đúng phần thiếu, bảo toàn kiến thức đã có; chống lặp yêu cầu tương đương trên cùng digest trong run. Đủ số từ không đồng nghĩa với đạt chất lượng.
- Ưu tiên phục hồi ứng viên có tiến triển và đủ runway; nghiên cứu thêm theo ngân sách nếu vẫn còn slot manuscript. Chọn model theo khả năng quan sát, chi phí và cooldown; không thay đổi hạn mức Free Tier hay bỏ qua Retry-After.
- Sửa giới hạn truy cập theo block. Có thao tác human review tường minh bằng digest, không tự thay đổi verdict hoặc publish. Xem `docs/CONVERGENT-EDITORIAL-v3.3.4.md` và `docs/QA-v3.3.4.md`.
- Không thay đổi các mức sàn điểm, độ sâu, citation, kiểm tra prompt, Strict Release, Integrity, chống trùng hoặc các điều kiện xuất artifact. Không đọc checkpoint/bản nháp từ run khác. Kiểm thử offline không thay thế nghiệm thu production.

## v3.3.3: kiểm tra độ đầy đủ kiến thức và artifact

- Giữ nguyên provider adapter v3.3.2, quota, các điểm sàn và quality gate. Không tự đăng Blogger, không cam kết luôn có bài ready khi nguồn, model, quota hoặc chất lượng không đạt.
- Với production fresh/deep/adaptive/section-first, tài liệu chính đã thu thập từ 2.200 ký tự chuẩn hóa trở lên được chia theo thứ tự thành các đoạn liên tục. Bản đồ kiến thức trước khi viết phân loại toàn bộ đoạn, giữ trích dẫn nguyên văn và các thuật ngữ thiết yếu. Blueprint phân công từng yêu cầu kiến thức. Review độc lập sau Quality Review kiểm tra cả yêu cầu cốt lõi, phạm vi bị loại và đóng góp của từng section. Không chỉ đếm từ khóa hoặc độ dài. Nguồn ngắn vẫn đi qua hệ thống kiểm duyệt sẵn có và giữ toàn văn nguồn chính trong context khi phù hợp giới hạn payload.
- Lỗi nội dung chuyển đến sửa block có mục tiêu; không gọi lại cùng audit chỉ để đổi verdict. Bản sửa phải giữ các kiến thức đã có và được kiểm chứng lại theo digest mới. Các hồ sơ cùng digest chỉ dùng trong run hiện tại.
- Workflow không bắt buộc với bài giải thích. Chặn chuyển tiếp cuối đến bước không có; một bước độc lập có thể hợp lệ. Citation ID chỉ được chuyển thành liên kết khi có bằng chứng hợp lệ tại block. Không để lộ ID trong prose. SEO metadata được đối chiếu với nội dung; nhãn editorial_lane không thay đổi discovery hoặc xác nhận search volume.
- Kiểm tra artifact offline: `python -m src.qa_acceptance reports/<run-id>.json`. Tệp `manuscript.json`, `research.json`, `evidence-snapshot.json`, `quality-report.json`, `metadata.json`, `sources.json`, Markdown và HTML cần có đủ. Kiểm tra replay audit, hash và render lại exact manuscript. Đây là kiểm tra nhất quán, không xác minh sự thật độc lập hay thay thế người duyệt.
- Xem [thiết kế v3.3.3](docs/EDITORIAL-SUBSTANCE-v3.3.3.md) và [QA v3.3.3](docs/QA-v3.3.3.md). Không tăng quota hoặc hạ chuẩn để bù chi phí map/review. Chỉ nghiệm thu production khi người biên tập chấp nhận bài thật.

## v3.3.2: duy trì tiến độ trong cùng run, không hạ chuẩn

- Sửa sự cố `52911191222-1`: backoff gián đoạn tạm thời 5/10/20/40/60 giây trong chế độ fresh-only có deadline, reset streak khi nhận phản hồi, circuit breaker sau 5 lỗi tạm thời liên tiếp trên cùng model. Không rút ngắn HTTP Retry-After/Google RPC RetryInfo; nếu không đủ ngân sách hoặc giới hạn cấu hình thì dừng. Không thay đổi allowlist hay RPM/TPM/RPD.
- Giữ nguyên đối tượng và dữ liệu của lời gọi đang gián đoạn khi retry ngay trong stack hiện tại. Không chuyển sang chủ đề khác chỉ để đợi cùng model; chỉ xét chuyển khi một model khác thực sự khả dụng ngay. Không nạp checkpoint cũ; nếu retry tại chỗ hết khả năng, ghi nhận deferral, không cam kết tiếp tục sau khi stack đã thoát.
- Bỏ reserve giả khi queue trống; 480 giây tổng chờ vẫn là giới hạn. Candidate có tiến độ được điều phối từ sàn 240 lên tối đa 360 giây khi ngân sách run, deadline và reserve thực tế cho phép. Không bỏ qua chờ bắt buộc; không đòi thêm 1 giây nếu không cần chờ. Phân biệt thời gian pacing và provider backoff trong telemetry.
- 429 chưa rõ phạm vi trong production được xử lý thận trọng như giới hạn chung; lưu cửa sổ shared rate limit trong state để không vượt khi chạy lại. Các trường `editorial_interruptions` (tối đa 200), `provider_shared_rate_until` chỉ là lịch sử kỹ thuật; không dùng làm đầu vào biên tập. Không reset state/quota, không chờ reset RPD trong cùng run.
- Ghi `provider_backoff_events`, `stage_interruptions`, `stage_continuations`, `wait_allocation_events`, `recovery_reserve_events`, `generation_metrics.wait_seconds_by_reason` và `work_capacity_checks`. Ước tính request còn là heuristic điều phối, không phải quota thực tế hay bảo đảm đủ để hoàn thành bài.
- Xem [thiết kế, lộ trình và điều kiện nghiệm thu v3.3.2](docs/PROVIDER-RESILIENT-v3.3.2.md) và [QA v3.3.2](docs/QA-v3.3.2.md). Bắt buộc kiểm tra artifact của run live bằng `python -m src.qa_acceptance reports/<run-id>.json` và duyệt nội dung thủ công. Kiểm thử giả lập không chứng nhận chất lượng Gemini live.

## v3.3.1: phục hồi hội tụ, kiểm chứng tác dụng và phạm vi

- Phân biệt lệnh setup/build/launch với thao tác tự động trên dữ liệu; kiểm tra riêng tác dụng được tuyên bố và privacy guarantee. Không coi lệnh hợp lệ là chứng minh mọi tính năng.
- Sửa định danh anchor chính xác, giữ record đúng cùng digest; tách mệnh đề factual khỏi cách dẫn ý kiến. Hai lần lỗi material cùng record không tiến triển dẫn tới đường sửa block, không retry tương đương vô hạn.
- Semantic Patch có giao dịch tạm: phục hồi citation, một lượt sửa thiếu chiều sâu khi phù hợp, kiểm tra lại toàn bộ, rollback nếu lỗi. Không sửa block khác; không có quyền tự phê duyệt.
- Ưu tiên ứng viên gần đạt theo phạm vi block, giải phóng reserve đã hết nhu cầu. Chính sách v3.3.1 từng giới hạn 480s/run, 240s/candidate; v3.3.2 đã thay thế cách điều phối theo mô tả trên. RPM/TPM/RPD và deadline vẫn được giữ nguyên.
- Lưu dữ liệu replay cùng run và ghi rõ lỗi, digest, registry, bản vá. Các tệp này chỉ dùng QA, không nạp ở run tiếp theo.
- Xem [thiết kế v3.3.1](docs/CONVERGENT-RELEASE-v3.3.1.md) và [QA v3.3.1](docs/QA-v3.3.1.md). Không chạy live Gemini trong bộ kiểm thử offline; phải nghiệm thu full run thật trước khi xác nhận production.

## v3.3.0: ưu tiên hoàn thành trước khi tạo thêm bản thảo

- Scheduler kiểm tra hàng đợi hoàn thiện **trước mỗi ứng viên mới**, không chờ hết vòng viết. Ưu tiên hồ sơ kiểm duyệt thiếu trên bản thảo đủ chiều sâu và điểm số; không tự PASS. Thử lại tối đa 3 ứng viên trong cùng run, mỗi ứng viên một lượt phục hồi. Khi provider không khả dụng, ghi rõ lý do admission và bảo toàn dữ liệu chẩn đoán; không phục hồi bản thảo giữa các run.
- Giữ tổng ngân sách chờ 480 giây/run và 240 giây/ứng viên; dành 120 giây trong ngân sách hiện có cho completion. Kiểm tra runtime, model hợp lệ, local quota ledger và cooldown trước khi nhận thêm công việc. Không reset quota, không tăng hạn mức Free Tier, không dùng model trả phí. Số response còn lại là ước lượng tối đa từ ledger, không phải số liệu live của Google.
- Gate source recovery: lựa chọn cặp nguồn/anchor theo gate cụ thể, phân giải trong registry đúng request, loại tham chiếu chưa giải quyết ở lần thử trước, lưu nguyên nhân sai anchor và registry để tái hiện. Giữ yêu cầu kiểm chứng bằng chứng liên tục và reviewer độc lập.
- SEO: tách lựa chọn central subject xuất hiện trong bản thảo khỏi related entities có căn cứ nguồn. Phục hồi đúng lỗi `SEO_SUBJECT_SCOPE`. Claim coverage: cung cấp câu thiếu ánh xạ, unit ID và vị trí ký tự cho reviewer; không miễn kiểm tra câu bị nhận diện là mệnh đề thực tế.
- Phân biệt duplicate bài đã đăng với duplicate/missing risk records. Chuẩn hóa dấu backtick quanh URL literal đã được cho phép trong trường prose, không thay nội dung URL hay lệnh; không nới allowlist hoặc kiểm tra an toàn. Không nhận bản vá giữ nguyên nhận định bị bác bỏ.
- Tái sử dụng risk record chỉ trong run hiện tại khi ngữ cảnh/digest đầy đủ không đổi; giữ negative findings. Đánh giá toàn thể, strict gates, final integrity, prompt trials và export checks vẫn bắt buộc. Thu gọn phần diagnostic trùng lặp trong payload nhưng giữ nội dung, bằng chứng và lỗi thực tế.
- Chi tiết: [Thiết kế v3.3.0](docs/COMPLETION-PRIORITY-v3.3.0.md), [QA v3.3.0](docs/QA-v3.3.0.md). 465 kiểm thử kế thừa + 21 hồi quy mới đã đạt trong các đợt kiểm tra độc lập. Kiểm thử kết hợp mô phỏng lỗi gate và HTTP 503 đã tạo được hai tệp ready, không phải chứng nhận Gemini live. Nghiệm thu production vẫn cần run `full` thực tế và `python -m src.qa_acceptance reports/<run-id>.json`.

## v3.2.9: sửa sai validator, phục hồi hồ sơ và hoàn tất cùng run

- Publication QA: chỉ sửa tiêu chí có hồ sơ thiếu/sai ID, giữ đánh giá và điểm hợp lệ; verdict `revise` không bị thay thành `pass` trên bản không đổi. Không viết lại bản thảo vì một ID không hợp lệ.
- CLI: nhận diện cấu trúc lệnh như `docker volume create`, `mkdir`, `pnpm install`, `git clone`; phân biệt nhận diện, cú pháp và bằng chứng. Chỉ kiểm tra tĩnh, không tải/chạy script hoặc mã sản phẩm. URL artifact trong lệnh phải xuất hiện trong nguồn thu thập; URL loopback chỉ là literal. Chặn mẫu tải script chuyển thẳng vào shell, yêu cầu kiểm tra và xác minh trước khi chạy. Không nới network allowlist.
- Strict Release: chọn anchor có ID và scope, sửa slot SEO entity sai bằng registry, cung cấp phản hồi cụ thể về claim trùng và mệnh đề cần tách. Khôi phục hồ sơ thiếu theo digest; chỉ giữ Unit record khi nội dung, claim mapping, topic, brief và evidence không đổi. Mọi gate tổng thể, feature inventory và SEO chạy lại khi sửa bài; Final Integrity và kiểm tra export vẫn bắt buộc.
- Giữ ID slot kế hoạch; phục hồi section bắt buộc bị thiếu bằng thao tác insert đúng vị trí, thay vì replace vị trí không tồn tại. Bản vá không đưa thêm lỗi mới, không hạ chuẩn.
- Sau khi vòng ứng viên mới dừng, nếu chưa đủ bài và còn ít nhất 180 giây, thử phục hồi tối đa 3 ứng viên đã xử lý trong **chính lượt chạy hiện tại**, một lần mỗi topic, ưu tiên hồ sơ QA lỗi. Mỗi lượt có tối đa 480 giây trong deadline chung, không tăng quota hoặc số bản thảo mới; không phục hồi ứng viên bị ngắt trước khi có bản thảo được xét, không đọc `pending`/checkpoint/cache của run cũ. Dừng ngay khi đủ bài hoặc chạm giới hạn.
- Report: `publication_record_recovery`, `quality_record_reuses`, `strict_release_audits[].unresolved_records`, `.unit_digests`, `.recovery`, `missing_slot_recovery`, `current_run_recovery`, `candidate_budget.same_run_recovery_attempts`, `publication_checks.locations`. Phân biệt lỗi nội dung thật và lỗi hồ sơ; chưa có bằng chứng thì vẫn không xuất.
- [Thiết kế v3.2.9](docs/VALIDATOR-RECOVERY-v3.2.9.md), [QA v3.2.9](docs/QA-v3.2.9.md). Kiểm thử production incident replay sử dụng report thực và provider/nguồn mô phỏng, không chứng minh độ tin cậy Gemini thực. Nghiệm thu run mới bằng `python -m src.qa_acceptance reports/<run-id>.json` và duyệt người thật.

## v3.2.8: hoàn thành bản thảo trong ngân sách thực tế

- Phân loại HTTP 400, không lặp lại cùng request; thử schema đơn giản cho lỗi schema/kích thước có thể phục hồi, không dùng lại schema lỗi cho các section tiếp theo.
- Giới hạn chờ tích lũy 480 giây/run, 240 giây/ứng viên; admission dựa trên thời gian còn lại, ưu tiên sửa bản thảo gần đạt. Không vượt giới hạn Free Tier hoặc deadline.
- Tiếp tục sửa thiếu chiều sâu khi có tiến bộ; sửa workflow theo lỗi cụ thể, giữ lại phản hồi bị từ chối để sửa tiếp trong cùng run. Semantic patch chỉ sửa một block mỗi request.
- Research anchor và finding-level repair, giữ bằng chứng hợp lệ; SEO theo đối tượng trung tâm thực tế, không ép bài phân tích phải có tên sản phẩm. Tách dữ kiện, khuyến nghị và suy luận; kiểm chứng lại toàn bài khi nội dung đổi.
- Không thay đổi điểm sàn, điều kiện xuất bài, chính sách fresh-only hoặc production configuration. Xem [thiết kế](docs/COMPLETION-FIRST-v3.2.8.md) và [QA](docs/QA-v3.2.8.md). Nghiệm thu production vẫn cần run `full` thực tế và `python -m src.qa_acceptance reports/<run-id>.json`.

## v3.2.7: kiểm chứng đúng dữ kiện, phục hồi trong cùng lần chạy

- Nếu tất cả model đang cooldown tạm thời, giữ nguyên lời gọi và hồ sơ đã hoàn tất; chờ cửa sổ khả dụng theo ngân sách còn lại. Thêm tối đa ba vòng phục hồi theo deadline, giới hạn tổng thời gian chờ mở rộng 360 giây mỗi lời gọi, giữ ít nhất 90 giây xử lý cuối; không chờ reset quota hay gọi vòng qua giới hạn chung. Model đang cooldown không đứng đầu danh sách khả dụng.
- Kiểm tra ánh xạ nguồn bằng đại lượng có kiểu: phần trăm, bội số, thời gian, giờ công, giá và vai trò token đầu vào/đầu ra. Tách chỉnh sửa, tách lớp, tạo và xuất định dạng. Anchor nguyên văn chỉ chứng minh vị trí, không chứng minh ngữ nghĩa. Reviewer toàn bài vẫn phải đối chiếu điều kiện, đối tượng so sánh và ngoại lệ.
- Khôi phục claim sai nguồn bằng ID và đoạn nguồn nguyên vẹn đã thu thập, giữ quyết định tiêu cực; review toàn bộ trước xuất. Dùng context gọn hơn cho Unit/Risk; không rút gọn bài ở các cổng tổng thể. Khi Final Review bị cắt output, tách risk, sau đó score/publication nếu cần; giữ toàn bộ điều kiện chặn.
- Xét khả năng kiểm chứng và độ trùng ý để sắp lịch thử ứng viên; không thay đổi ngưỡng chất lượng hay nhóm tín hiệu hiện tại. Chỉ dùng nguồn dự phòng đã cấu hình, không vượt robots exclusion. Related-post novelty được kiểm tra trước khi viết nếu phát hiện bài liên quan.
- Ghi nhận `candidate_deferrals`, `stage_costs`, `model_routing[].deferred`, `audit_interruptions`, `source_fallbacks`, `prewrite_novelty` và tiến độ thực tế. Checkpoint vẫn không được xuất bản và không được nạp ở run tiếp theo.
- Xem [Thiết kế v3.2.7](docs/RESILIENT-EXECUTION-v3.2.7.md) và [Báo cáo QA v3.2.7](docs/QA-v3.2.7.md). Sau khi chạy `full` thực tế, dùng `python -m src.qa_acceptance reports/<run-id>.json` ở root repo để kiểm tra report và bộ file ready đồng nhất. Lệnh chỉ kiểm tra hồ sơ, không gọi API và không thay thế duyệt bài của aHí. Exit code 1 nếu không có bài ready hoặc hồ sơ thiếu.

## v3.2.6: phục hồi đúng lỗi, không hạ chuẩn

- Kiểm tra độc lập theo lô nhỏ và bốn schema riêng: units, gates, feature scope, SEO. Sửa đúng hồ sơ thiếu/sai trước khi phán định; không dùng điểm cao để bù cổng bắt buộc.
- Anchor ID có phạm vi theo đoạn bài và nguồn; kiểm tra nguyên văn khi giải ID, không thay bằng fuzzy match. Giữ phán định tiêu cực và chặn xung đột, không chọn kết quả PASS thuận tiện hơn.
- Chia bản vá nội dung theo nhóm tối đa ba block; xác minh toàn bộ bản sau sửa. Chỉ rõ vị trí sao chép và đo tiến độ từng bản vá, giữ cổng 20 token liên tiếp.
- Điều phối model theo kết quả cùng lượt chạy; chia nhỏ payload khi output bị cắt; chừa ngân sách thời gian cho báo cáo và state. Không đổi allowlist, quota, fresh-only, điểm sàn hay điều kiện xuất bài.
- Xem `strict_release_audits[].coverage`, `.recovery` và `generation_metrics` để phân biệt lỗi nội dung, hồ sơ đánh giá và API. Xem [thiết kế v3.2.6](docs/ADAPTIVE-AUDIT-v3.2.6.md) và [QA v3.2.6](docs/QA-v3.2.6.md).

## Kiểm tra kết quả

Báo cáo JSON có `application_version: 3.3.3`, `editorial_run_policy: fresh_only`, `previous_work_ignored`, `topic_decisions[].current_signal_band`, `topic_decisions[].discovery_rank` (ứng viên được chọn), `resumed_checkpoints: []`, `pending_topics: 0`. Cache hit cùng lượt chạy vẫn có thể lớn hơn 0. Chỉ `ready_output_paths` và `generated_articles` xác nhận bài tự động đã xuất thành công. Không coi checkpoint/rejected là bài ready.

Chi tiết: [FRESH-DISCOVERY-v3.1.0.md](docs/FRESH-DISCOVERY-v3.1.0.md), [QA-v3.1.0.md](docs/QA-v3.1.0.md). Các tài liệu phiên bản trước mô tả chính sách lịch sử; khi có khác biệt, README và tài liệu v3.3.3 được ưu tiên.

## v3.1.1: hoàn thiện bản nháp trong chính lượt chạy

Nếu bản nháp chưa vượt kiểm tra cục bộ, ứng dụng chuẩn hóa định dạng an toàn, kiểm tra lại trích dẫn, rồi sửa riêng các trường/mục/bước lỗi bằng LocalPatch. Bản vá phải giảm số lỗi hoặc deficit, không đưa thêm lỗi mới hay làm giảm chiều sâu bắt buộc. Báo cáo Actions hiển thị lỗi thực tế trong `Article rejection details` và `Research/prewrite diagnostics`. Fresh-only, quota và các cổng kiểm duyệt không đổi. Tối đa 3 bản nháp mặc định, tối đa 6 ứng viên nghiên cứu khi max_articles=1 (không phải giới hạn request API). Xem [LOCAL-COMPLETION-v3.1.1.md](docs/LOCAL-COMPLETION-v3.1.1.md).

## v3.2.0: hoàn thiện nội dung theo từng mục, kiểm tra đúng bản cuối

Mặc định `section_first` trong chế độ fresh/deep/adaptive. Khung bài xác định câu hỏi và đóng góp của từng mục; Gemini viết từng nhóm hai mục theo mục tiêu văn xuôi; giữ lại mục hợp lệ, chỉ thử lại mục thiếu hoặc yếu. Mọi sửa đổi sau đánh giá chất lượng vẫn qua kiểm duyệt đầy đủ, thử prompt và kiểm tra digest trước xuất. Không đổi ngưỡng chất lượng, model hoặc quota. `whole_article` còn là chính sách tương thích có chủ đích và phương án fallback khi khung bài không sử dụng được.

Để tránh chạy nhầm commit, đặt `AI_TREND_EXPECTED_VERSION: "3.3.3"` trong env của job hiện tại (tùy chọn). Validate/full sẽ chặn phiên bản không khớp trước khi gọi API. Kiểm tra `git_sha` của báo cáo, `draft_generation_policy`, `draft_section_attempts`, `drafting_contracts` và `ready_output_paths` của run mới. Không dùng output cũ để nghiệm thu run mới.

Đọc [Báo cáo rà soát hệ thống](docs/SYSTEM-AUDIT-v3.2.0.md) và [QA](docs/QA-v3.2.0.md). Kiểm thử offline không thay thế thử nghiệm Gemini/GitHub Actions thực tế. Nếu nguồn hoặc chất lượng không đạt, vẫn không xuất bài. Không tự động đăng.

## v3.2.1: chất lượng đăng blog và nguồn ở cuối bài

Giữ section-first và fresh-only. Tất cả nguồn đối chiếu được tổng hợp ở cuối bài Markdown/HTML, giữ claim/excerpt trong research.json và audit. Chặn prompt tạo log giả dùng để xác nhận thao tác thật, kiểm tra chuỗi lệnh đặc thù (npx/uvx/bunx/pnpm dlx/yarn dlx và plugin) theo tài liệu thu thập, cho phép sửa đúng bước kiểm chứng giả thành command/action mà không làm mất prompt thật. Đánh giá đoạn lặp, lời văn tuyệt đối, đóng góp riêng, kết luận có điều kiện; đối chiếu văn xuôi với toàn bộ corpus lượt quét hiện tại và RSS. Không thêm model, vòng chấm văn phong riêng, quota, lịch chạy hoặc tự xuất bản. Xem [PUBLICATION-QUALITY-v3.2.1.md](docs/PUBLICATION-QUALITY-v3.2.1.md).


## v3.2.2: nghiệm thu kỹ thuật và biên tập theo QA

- Phân loại theo nội dung workflow: không đưa lệnh CLI vào thử nghiệm prompt văn bản. Kiểm tra placeholder, cú pháp Bash (chỉ phân tích, không thực thi) và toàn bộ chuỗi tham số đặc thù sản phẩm với ví dụ nguyên vẹn đã thu thập. Chuỗi chưa có căn cứ cần sửa hoặc thu hẹp phạm vi; không ghép các tùy chọn từ ví dụ khác nhau.
- Đọc thêm tối đa hai tài liệu liên kết hợp lệ trong cùng repository, trong giới hạn nguồn cấu hình. Tài liệu cùng dự án không tăng số nhà xuất bản độc lập. Không tải và chạy mã sản phẩm.
- Sáu quyết định nghiệm thu bắt buộc trong bước chấm điểm hiện có của chế độ fresh/deep/adaptive: kỹ thuật, hành trình độc giả, dữ liệu/chi phí, phạm vi/tiêu đề, đóng góp riêng, giọng văn/mật độ thông tin. Điểm cao không bù trừ quyết định revise. Bản sửa phải kiểm duyệt lại; báo cáo gắn kết quả với digest bản cuối.
- Phân biệt hot trend có tín hiệu đủ mạnh với phát hiện mới/công cụ hữu ích; tín hiệu proxy không phải lượng tìm kiếm thực tế. Không tăng giới hạn quota hoặc tự động đăng.
- Nguồn tham khảo vẫn ở cuối bài; lưu ánh xạ nguồn và hồ sơ kiểm duyệt riêng. Tính chính xác kỹ thuật, tính nguyên bản và hiệu quả trên môi trường người đọc vẫn cần nghiệm thu thực tế; `ready` là trạng thái ứng dụng, không phải chứng nhận độc lập.

Xem [Thiết kế Release QA](docs/RELEASE-QA-v3.2.2.md) và [Kết quả kiểm thử](docs/QA-v3.2.2.md).


## v3.2.3: kiểm chứng điều kiện, dữ kiện rủi ro và giá trị mới

- Giữ các đoạn nguồn về điều kiện truy cập, giới hạn, benchmark, giá và phiên bản trong context; đọc thêm tối đa bốn tài liệu chính thức liên kết từ trang chủ đề, không cộng thành nhiều nhà xuất bản độc lập. Không chạy mã sản phẩm.
- Kiểm tra kế hoạch dùng sản phẩm hạn chế truy cập ngay trước khi viết. Cho phép một lần sửa phạm vi trong cùng lượt chạy. Mọi nhận định rủi ro phát hiện độc lập từ bản thảo cuối phải có phán quyết và đoạn bằng chứng có thật; kiểm tra lại số đo, đơn vị, điều kiện và các suy diễn từ token sang giá/độ trễ. Các lỗi chặn không được bù bằng điểm số cao.
- Cấu trúc bài deep/adaptive/section-first có tối thiểu bốn mục phát triển, mục tiêu và giới hạn tối đa tùy loại bài. Giữ sàn văn xuôi và chất lượng. Chỉ mở rộng khi bổ sung nội dung hữu ích; chặn bổ sung gần như lặp lại, đưa các cặp đoạn nghi ngờ vào đánh giá biên tập.
- Nhận diện tên sản phẩm con trong bài cũ, yêu cầu giải trình giá trị mới. RSS bảo toàn inline code, lưu code block riêng, tách feed description với toàn văn lấy từ trang bài viết. Không sử dụng bài đã đăng làm nguồn dữ kiện cho chủ đề mới.
- Lưu `evidence-snapshot.json`, `risk_checks`, `related_checks`, quyết định integrity và digest bài cuối. `ready` chỉ là machine acceptance; `publication_state: rss_observed` chỉ khi khớp bài trong RSS; `qa_rejected` và `withdrawn` không còn là cản trở history. Không tự tuyên bố human-approved hoặc published.
- Markdown/HTML vẫn đặt nguồn tham khảo cuối bài. Quota, model, lịch chạy, fresh-only và chống trùng không đổi. Cơ chế nhận diện rủi ro và thực thể là heuristic, không thay thế kiểm chứng ngữ nghĩa hoặc chạy sản phẩm thực tế. Xem [thiết kế](docs/EVIDENCE-INTELLIGENCE-v3.2.3.md) và [QA](docs/QA-v3.2.3.md).

## v3.2.4: sửa điểm nghẽn hoàn thiện và hồ sơ bằng chứng

Tách sửa hồ sơ kiểm chứng khỏi sửa nội dung; giữ các quyết định âm tính, đối chứng lại đoạn trích và số liệu. Ngân sách payload được đo theo đúng JSON/schema gửi đi, thu gọn dữ liệu lặp và chia risk records thành các nhóm nếu review tổng thể quá lớn. Toàn bộ bài viết và các cổng nghiệm thu vẫn bắt buộc. Bản thảo từng mục có claim mapping lỗi được giữ tạm trong cùng lượt chạy để sửa mapping; không chấp nhận mục chưa có căn cứ, không bổ sung tiêu đề trùng. Sửa workflow thiếu lệnh theo đúng bước; không công nhận bản vá chỉ kéo dài bài vài từ. Khi chưa đủ bài, thử thêm ứng viên mới trong giới hạn, không đọc checkpoint cũ.

Xem [Thiết kế và xử lý sự cố](docs/EDITORIAL-COMPLETION-v3.2.4.md), [QA](docs/QA-v3.2.4.md). Report mới có `candidate_budget`, `risk_record_repairs`, `payload_recovery` (khi phát sinh), `draft_slot_claim_repairs` và lỗi payload kèm kích thước. Bản `ready` phải qua toàn bộ gate trên đúng digest cuối. Không bảo đảm luôn có bài nếu nguồn, provider hoặc chất lượng không đáp ứng.

## v3.2.5: chặn xuất bản khi bất kỳ tiêu chuẩn bắt buộc nào chưa đạt

Đọc [thiết kế và quy trình nghiệm thu](docs/STRICT-PUBLICATION-v3.2.5.md). Không có nhánh nới lỏng điểm hay tự chấp nhận khi hết quota/retry. Chỉ `ready` sau khi kiểm tra từng đơn vị văn bản, điều kiện tính năng, quyền riêng tư, hồ sơ SEO, toàn bộ gate hiện hữu và đúng digest. `ready` chỉ là ứng viên để duyệt thủ công, không phải `published`.
