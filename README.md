# AI Trend & Blog Intelligence v2.8 — Surgical Completion

Nền tảng nghiên cứu công nghệ AI và biên tập bài tiếng Việt cho **ahi.id.vn**, vận hành trên GitHub Actions bằng Gemini Developer API Free Tier. Không có server, frontend, database server hay tự động xuất bản Blogger. Đây là công cụ hỗ trợ biên tập; mọi bài đạt ngưỡng vẫn cần con người kiểm tra trước khi đăng.

## Latest update: v2.8 — Surgical Completion & Recovery

Khắc phục sự cố run `52478242697-1`: phần văn xuôi đã đạt 1.450 đơn vị từ, chỉ còn ba bước workflow chưa đạt; không sửa lại cả bài để xử lý lỗi này. Tách sửa section và sửa từng WorkflowStep, lưu bản đã cải thiện sau mỗi bước, chọn checkpoint tốt nhất còn có bằng chứng hợp lệ, tránh bản sửa làm giảm chiều sâu. Các thao tác UI và lệnh terminal không bị ép thành AI prompt dài. Bài Prompt Workflow thực sự vẫn phải đủ số prompt và các trường bắt buộc. Khi chưa đạt, lưu `reports/checkpoints/<run>/<topic>/best_revision.json` và `candidate-review.md` (nếu không có lỗi định dạng không an toàn); bản xem trước không được đăng blog. Chỉ `output/` chứa bài qua toàn bộ kiểm tra. Báo cáo JSON có `workflow_completion_attempts` và `editorial_progress`.

**Nâng cấp từ v2.7:** giải nén overlay vào root repo, ghi đè các file có trong ZIP. Giữ nguyên config, state, reports/checkpoints, output và rejected. Chạy Validate project rồi `full`, `max_articles=1`; giữ nguyên thiết lập model và quota hiện có. Chi tiết, phép tái dựng run thật và giới hạn: [COMPLETION-RECOVERY-v2.8.md](docs/COMPLETION-RECOVERY-v2.8.md). Không đảm bảo có bài nếu Gemini tiếp tục không phản hồi hoặc bằng chứng/kiểm duyệt không đạt.

## Previous update: v2.7 — aHí Editorial Depth

Không chấp nhận bài có các mục chỉ là dàn ý hoặc đoạn tóm tắt. Đếm phần văn xuôi thực sự (không tính heading, bảng, danh sách, code/prompt), áp dụng ngưỡng theo loại bài, phát triển từng mục thiếu và kiểm tra từng câu hỏi độc giả. AI prompt có sáu trường, đầu vào tái sử dụng, nhiệm vụ, ràng buộc, artifact đầu ra và kiểm tra chất lượng. Không đánh tráo lệnh terminal/thao tác GUI thành prompt. Giữ kiểm chứng nguồn, originality, Quality Gate 90/100, bản đối chứng cuối và duyệt thủ công. Số đo không phải chứng nhận chất lượng SEO hay độ đúng tuyệt đối.

**Nâng cấp từ v2.6:** giải nén overlay v2.7 vào root repository. Không xóa config, state, output, reports hoặc rejected; không đổi quota. `editorial_depth_profile=deep` mặc định trong mã nguồn, không cần thêm biến hoặc ghi đè cấu hình. Chạy Validate project bằng commit mới, sau đó full một bài. Xem [EDITORIAL-DEPTH-v2.7.md](docs/EDITORIAL-DEPTH-v2.7.md), [bộ prompt video mẫu](docs/EXAMPLE-VIDEO-WORKFLOW-v2.7.md) và [QA](docs/QA-v2.7.md). Bài đã xuất từ v2.6 không tự cập nhật; ứng dụng giữ chống trùng và lịch sử, không tạo lại bài cũ chỉ vì nâng cấp.

## Previous update: v2.6 — aHí Editorial Integrity

Nâng cấp từ v2.5, thêm hồ sơ phong cách biên tập `prompts/ahi_editorial_voice.md`, đối chứng ý nghĩa của bằng chứng trước khi viết (`prewrite_integrity`) và lượt rà soát riêng sau Quality Gate (`integrity_final_review`). Bài phải thể hiện luận đề, phản đề, khuyến nghị có điều kiện và đóng góp thực hành nguyên bản trong chính văn. Kiểm tra tất cả claim và khối nội dung, từ chối đoạn dịch sát/ghép nguồn, kiểm tra chồng lặp chuỗi từ trên nguồn đã thu thập. Chỉ xuất ready khi tất cả điều kiện đạt, audit khớp digest của bài cuối. Chưa phải xác minh độc lập của con người hay kiểm tra đạo văn toàn Internet. Không bịa trải nghiệm của aHí; giữ yêu cầu duyệt thủ công.

**Nâng cấp:** giải nén overlay v2.6 vào root repository v2.5, ghi đè file có trong gói; không xóa state/config/output/rejected/reports. Không cần thay đổi API key hoặc quota. Xem [EDITORIAL-INTEGRITY-v2.6.md](docs/EDITORIAL-INTEGRITY-v2.6.md). Một bài mới cần thêm 2 lượt Gemini trong trường hợp không cache/retry/repair; checkpoint cũ được đối chứng lại và không dùng điểm cũ để xuất bản.

## Previous update: v2.5 — Article Completion

Lượt chạy `52464288985-1` đã sinh bản nháp nhưng không có bài ready: lỗi thiếu độ dài và quy tắc 35 từ áp dụng nhầm cho thao tác kỹ thuật. v2.5 đưa số đo cụ thể vào prompt, bổ sung nội dung theo phần thiếu, phân biệt prompt AI với command/action, và ưu tiên phục hồi revision có bằng chứng còn hợp lệ trước khi nghiên cứu chủ đề mới. Vẫn giữ Quality Gate 90/100, các điểm sàn, kiểm chứng nguồn, quota từng model và yêu cầu final review. Xem [COMPLETION-v2.5.md](docs/COMPLETION-v2.5.md) để cập nhật và kiểm tra kết quả.

## Previous update: v2.4 — Evidence Recovery

Sửa lỗi hồ sơ nghiên cứu của lượt chạy `52460665439-1`: chỉ dùng document ID trong prompt; chuẩn hóa nhầm ID registry khi đoạn trích xác định được đúng một tài liệu; không tính nguồn chưa có trích đoạn hợp lệ. Phân biệt tài liệu chính thức/README của dự án với nguồn đối chiếu độc lập. Chủ đề repository đủ chiều sâu có thể được viết trong phạm vi tài liệu dự án, bắt buộc công khai giới hạn chưa có đối chiếu độc lập. Không hạ điểm chất lượng 90/100. Các checkpoint chưa kiểm duyệt được lưu dưới `reports/checkpoints/<run>/<topic>/` và kèm trong workflow artifact. Quota từng model vẫn theo v2.3, không có cap tổng. Thời gian cooldown HTTP 503/504 được rút ngắn; HTTP 404 và chặn quota nhà cung cấp vẫn giữ nguyên. Xem [EVIDENCE-RECOVERY-v2.4.md](docs/EVIDENCE-RECOVERY-v2.4.md).

## Latest update: v2.3 — Provider Quota

Bản nâng cấp trực tiếp từ v2.2.1, sử dụng RPM/TPM/RPD riêng của từng Gemini model theo bảng Free Tier tại AI Studio ngày 29/12/2026 do người dùng cung cấp. Bỏ hoàn toàn giới hạn tổng 24 request/ngày, 18 request/run và bước `reserve` của GitHub Actions. Danh sách model ưu tiên Flash-Lite; toàn bộ pipeline và Quality Gate v2.2 vẫn giữ nguyên. Xem [PROVIDER-QUOTA-v2.3.md](docs/PROVIDER-QUOTA-v2.3.md) để nâng cấp và xem kết quả QA.

**Repository hiện có:** giải nén gói nâng cấp vào root repository, ghi đè file có trong ZIP; gói không chứa state, output, rejected, reports, settings.yaml, sources.yaml, categories.yaml hay scoring.yaml. `config/models.yaml` được cập nhật cấu hình quota riêng và thứ tự model; hợp nhất model tùy chỉnh nếu có. Không xóa state, lịch sử hoặc quota cũ. Các khóa quota tổng cũ trong settings/Variables được bỏ qua, có thể xóa để tránh nhầm. Chạy Validate project bằng commit mới, sau đó full; không phải đợi reset giới hạn cũ nếu provider còn quota. Giữ `GEMINI_API_KEY` và `FREE_TIER_CONFIRMED`.

## 2. Khởi tạo trên GitHub

1. Tạo repository hoặc sử dụng repo hiện có; đưa toàn bộ thư mục dự án vào root của repo (phải có `.github/workflows/`).
2. Tạo API key ở [Google AI Studio](https://aistudio.google.com/api-keys), kiểm tra project có Free Tier và không liên kết billing. Xem [pricing](https://ai.google.dev/gemini-api/docs/pricing) và [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).
3. Repository **Settings → Secrets and variables → Actions → Secrets → New repository secret**: tên `GEMINI_API_KEY`, giá trị là key thật.
4. Tab **Variables → New repository variable**: tên `FREE_TIER_CONFIRMED`, giá trị `true` (chỉ sau khi xác minh Free Tier). Biến này bắt buộc cho lịch chạy tự động. Nếu chỉ chạy thủ công, có thể tick `confirm_free_tier` trong Run workflow thay cho biến này; mặc định false. Xác nhận là cam kết của quản trị viên, không phải API kiểm tra billing. Nếu chưa xác minh, dùng dry-run/discovery-only.
5. Đảm bảo GitHub Actions được bật, repository cho phép `GITHUB_TOKEN` ghi kết quả vào nhánh mặc định. Kiểm tra Settings → Actions → General và branch protection/rulesets. Workflow kiểm thử chỉ có contents: read; job phát sinh bài viết có contents: write. Không cần PAT trong cấu hình tiêu chuẩn. Nếu policy cấm push, cần người quản trị cấp quyền phù hợp; không tắt bảo vệ nhánh chỉ để chạy automation.
6. Actions → **Validate project (no Gemini quota)** → Run workflow. Sau khi pass, chạy **AI Trend & Blog Intelligence** theo các mode ở dưới. Không cần thiết lập Python máy cá nhân.

### Các mode

| Mode | Hoạt động |
|---|---|
| `dry-run` | Kiểm tra YAML/model/state, không mạng, không Gemini, không commit state |
| `discovery-only` | Thu thập nguồn và tạo báo cáo ứng viên, không Gemini |
| `smoke-test` | Kiểm tra structured generation với request nhỏ và retry hữu hạn |
| `full` | Tất cả giai đoạn nghiên cứu, viết, đánh giá, sửa, xuất bài |

Đề xuất lần đầu: dry-run → discovery-only → smoke-test → full với `max_articles=1`. `category=prompts` dành cho prompt/workflow; để trống tất cả bộ lọc nếu muốn khám phá tự động. `product`, `topic` tùy chọn lọc nguồn theo tiêu đề, URL và văn bản; để trống khi khám phá tự động. Lịch `15 1 * * *` UTC tương ứng 08:15 giờ Việt Nam mỗi ngày; GitHub có thể chạy trễ. Chỉnh trong `.github/workflows/generate-articles.yml`.

## 3. Model pool — danh sách có thể thay đổi

`config/models.yaml` là nguồn cấu hình. Không có Primary Model/Fallback Model cố định trong code.

```yaml
order:
- gemini-3.5-flash-lite
- gemini-3.1-flash-lite
- gemini-3.6-flash
- gemini-3.8-flash
- gemini-helium
- gemini-4-hydrogen
- gemini-3-flash-preview
rate_limits:
  gemini-3.5-flash-lite: {rpm: 15, tpm: 250000, rpd: 500}
  gemini-3.1-flash-lite: {rpm: 15, tpm: 250000, rpd: 500}
  # Xem toàn bộ cấu hình từng model trong config/models.yaml.
```

`allowlist` lưu ngày xác minh Free Tier và tài liệu. Repository Variable `GEMINI_MODELS` có thể đổi thứ tự/chọn tập con. Khi bổ sung model, xác minh pricing/quyền truy cập, thêm vào `allowlist`, `rate_limits` và `order`. Bảng rate profile lấy từ dashboard project người dùng, không phải số quota trực tiếp được đọc qua API; cập nhật khi AI Studio thay đổi. Model có RPM, TPM hoặc RPD bằng 0 bị bỏ qua. Không dùng model trả phí, không xoay API key, không dùng Google Search Grounding. `gemini-3-flash-preview` đứng cuối do đã trả HTTP 404 ở project trước đây; kiểm tra API model ID nếu tiếp tục 404.

**Quota:** không giới hạn tổng request theo ngày hoặc lượt chạy. Pacing cửa sổ 60 giây riêng từng model dựa trên RPM và input TPM trong rate profile. Đếm số phản hồi thực nhận của từng model theo ngày Pacific để không vượt RPD đã khai báo; các attempt lỗi được lưu riêng, không mặc định coi là quota Google đã tiêu hết. Provider HTTP 429 quyết định khi quota thực tế hết sớm hơn; model-scoped daily quota chặn đúng model, quota chung hoặc daily scope không rõ dừng an toàn. HTTP 429 tạm thời dùng Retry-After/RetryInfo và cooldown tối thiểu một phút. 503/504, 404 và schema invalid sử dụng cơ chế fallback/cooldown của v2.2.1. SDK tự retry bị tắt; retry có giới hạn theo `MAX_RETRIES` (mặc định 0).

Các trường `max_requests_per_run`, `max_requests_per_day`, `max_requests_per_minute`, `max_input_tokens_per_minute`, `request_interval_seconds` cũ được chấp nhận để tương thích nhưng không còn được áp dụng; Variables tương ứng cũng không được đọc. `MAX_INPUT_TOKENS` / `MAX_OUTPUT_TOKENS` là kiểm soát kích thước dữ liệu biên tập trong từng request, không phải quota theo ngày/lượt. GitHub job timeout 50 phút, số bài/run và số vòng sửa vẫn hữu hạn. State quota cũ giữ nguyên lịch sử/reservations; các counter `model_usage` mới ghi nhận từ v2.3. Cache được kiểm tra trước khi gọi live và không tiêu quota. State được ghi an toàn trên runner và commit cuối lượt; nếu runner bị hủy trước khi commit, một phần ghi nhận mới có thể mất, nên Google luôn là nguồn quyết định quota cuối cùng.

## 4. Pipeline Editorial Research v2.1

```mermaid
flowchart TD
 A[Preflight + provider rate profile] --> B[31 source configurations]
 B --> C[Extract paragraphs, dates, origin and signals]
 C --> D[Python evidence-first shortlist / no Gemini calls]
 D --> E[Relevant source dossier / source policy]
 E --> F[Structured Research Brief + evidence validation]
 F --> G[Draft]
 G --> H[Review round 1]
 H --> I[Mandatory editorial restructuring]
 I --> J[Final review and deterministic checks]
 J --> K{Quality gate}
 K -- Pass --> L[Markdown / Blogger HTML / quality reports]
 K -- Fail --> M[Bounded repair + re-review or rejected]
 L --> N[State + report + Git commit]
 M --> N
```

### Research inputs

31 cấu hình nguồn mặc định (không phải 31 website duy nhất): official release/blog/docs, GitHub Releases, GitHub repository search, Hacker News Algolia, Hugging Face, arXiv, cộng đồng kỹ thuật, các hướng dẫn prompt từ Google, OpenAI, Anthropic và DAIR.AI. Nguồn public có thể thay đổi URL, điều khoản, robots và khả dụng. Mở rộng trong `config/sources.yaml`; không hardcode topic mới. `type`: `feed`, `links`, `github`, `hn`, `page`. `query` cấu hình search; GitHub `{cutoff}` là ngày đầu cửa sổ nghiên cứu; `evergreen` dành cho nguồn nền tảng, không phải tin mới; `publisher` nhận diện tổ chức, `link_pattern` giới hạn link; `official`, `reliability`, `priority`, `enabled`, `interval_hours` điều chỉnh từng nguồn.

Collector trích xuất title, publication/update date, tác giả/tổ chức, văn bản chính, đoạn văn, heading và code; lọc email/token theo mẫu nhận diện, tránh menu/script; chuẩn hóa URL, kiểm tra robots, giới hạn kích thước/timeout và redirect. Dùng URL public đã thu thập, không truy cập URL do AI tạo. Trích xuất heuristic không hoàn hảo; nguồn thiếu text bị bỏ qua. Không vượt paywall hoặc xử lý JS. Quản trị viên chịu trách nhiệm kiểm tra điều khoản cho từng nguồn. Không thu thập nội dung riêng tư.

Dossier tổng hợp nguồn liên quan từ toàn bộ tập đã thu thập, ưu tiên nguồn chính thức, chọn nhiều publisher, lọc URL trùng và nội dung đăng lại bằng fingerprint. Mặc định tối đa 5 nguồn/dossier, ưu tiên ít nhất 2 nhà xuất bản độc lập, hoặc 3 nếu không có nguồn chính thức. Nguồn liên quan phải có dấu hiệu cùng chủ đề; tài liệu prompt evergreen có thể là kiến thức nền, không chứng minh tính năng hoặc xu hướng mới. `official_primary_only` chỉ cho phạm vi hướng dẫn/phân tích dựa trên nguồn chính thức đủ nội dung và độ tin cậy, không dùng cho so sánh hoặc khẳng định đã xác minh độc lập. Bài phải có lưu ý chưa đối chiếu độc lập, vẫn vượt qua toàn bộ quality gate. Có thể tắt ngoại lệ qua `allow_primary_source_articles: false`. Phân biệt một nguồn từ nhiều URL với nguồn độc lập. Research Brief phải có tối thiểu 3 phát hiện riêng, excerpt thật (tối đa 20 từ), nguồn và độ chắc chắn, mâu thuẫn, dàn ý ít nhất 4 mục, ví dụ thực tế, rủi ro. Bài xuất phải có claim tương ứng chính sách nguồn, không chỉ liệt kê URL. Bộ lọc không chứng minh tuyệt đối rằng hai tổ chức không có quan hệ hoặc mọi tuyên bố đều đúng; con người vẫn cần review.

### AI prompt trends và multi-step workflows

Category `prompts` và type `AI Prompt Guide` / `Prompt Workflow`. Tìm kỹ thuật prompt, prompt chaining, context engineering, workflow tạo bài viết, hình ảnh, video, slide, mã nguồn, nghiên cứu và tài liệu. Community signals được phân loại GitHub stars, Hacker News points, gắn URL/timestamp; không phải số lượt dùng prompt, search volume hay chứng minh viral. Nguồn evergreen hỗ trợ hướng dẫn nhưng không tự trở thành xu hướng mới. Không bịa số liệu hoặc bê nguyên prompt dài từ nguồn.

Mỗi bài prompt phải có ≥3 bước trong `workflow_steps`: **mục tiêu/tiêu đề**, **đầu vào**, **prompt gốc hoàn chỉnh**, **đầu ra mong đợi**, **tiêu chí kiểm tra**, **chuyển tiếp**. Bước cuối nghiệm thu sản phẩm. Biến như `[INPUT: chủ đề]` là chỗ người đọc cung cấp dữ liệu trong bộ prompt. Render thành code block dễ copy trong cả Markdown và Blogger HTML. Hệ thống không thực thi các prompt thu thập được hoặc tự chạy workflow sản phẩm; ví dụ luôn đánh dấu chưa được chạy thử.

### Quality gate

Python chọn chủ đề không gọi Gemini. `min_topic_score: 75` là mốc ưu tiên xếp hạng, không phải điều kiện loại nguồn có căn cứ. Không hạ ngưỡng chất lượng bài. Research Brief xác định SEO keyword tiếng Việt, nhu cầu độc giả và dàn ý, có một lần sửa nhắm đúng lỗi evidence nếu cần. Mỗi bài phải qua 5 giai đoạn Gemini logic: Research Brief → Draft → Review 1 → Mandatory Revision → Final Review. Nếu còn lỗi, tối đa 1 vòng sửa bổ sung + đánh giá lại theo ngân sách. Final review là một yêu cầu độc lập (có thể cùng model nếu vẫn hoạt động), không phải kiểm duyệt viên độc lập hay bằng chứng thử nghiệm thực tế.

| Tiêu chí | Tối đa | Điểm sàn bắt buộc |
|---|---:|---:|
| Độ chính xác | 20 | 18 |
| Chất lượng nguồn | 15 | 12 |
| Chiều sâu | 15 | 12 |
| Giá trị thực tế | 15 | 12 |
| Tính nguyên bản | 10 | 8 |
| SEO/Search Intent | 10 | 8 |
| Tiếng Việt | 10 | 8 |
| Định dạng | 5 | 4 |

Điểm tổng mặc định **90/100**, giữ nguyên các điểm sàn. Chặn bài nếu có unsupported claim, nguồn/excerpt sai, trải nghiệm giả, sao chép hoặc trùng lặp đáng kể, section không đủ, prompt chain thiếu, lỗi metadata/HTML, hoặc dưới điểm sàn. Bài thường tối thiểu 750 từ (đếm xấp xỉ), ưu tiên dài phù hợp loại bài, không viết dài giả tạo. Điểm reviewer là chỉ báo, không phải số liệu Google. Nếu không đủ dữ liệu hoặc budget thì không xuất bài ready. Mặc định tối đa 1 bài/run, không bắt buộc tạo đủ.

## 5. Kết quả và quản lý trạng thái

```
output/YYYY-MM-DD/product/article-slug/
  article.md             # YAML front matter + bài Markdown
  article.html           # HTML fragment dành cho Blogger, không H1/head/body/script
  metadata.json          # title, SEO, description, labels, slug, search intent
  research.json          # dossier, brief, evidence mapping, workflow steps
  sources.json           # URL, publisher, dates, signal types
  quality-report.json    # điểm, từng vòng review, lỗi và cảnh báo
  quality-report.md      # báo cáo dễ đọc trực tiếp trên GitHub
```

`rejected/` chứa bản nháp bị loại và báo cáo; không tạo article.html ready cho bản không đạt. Topic thiếu dữ liệu hoặc hết quota được ghi nhận trong report/pending nếu thích hợp. `reports/<run-id>-<attempt>.json` chứa kết quả nguồn, trạng thái, `topic_decisions` (lý do, điểm, chính sách nguồn, anchor URL), `stage_progress` (stage, completed/cached/deferred/failed, model, kích thước input, request), research reports, model attempts (HTTP, thời gian, trường lỗi validation), quota, bài và đường dẫn. `DEFERRED` chỉ ra tiến độ đã lưu nhưng thiếu quota/model; `QUALITY_REJECTED` là không có bài vượt kiểm tra (workflow báo lỗi); `NO_QUALIFIED_TOPICS` chỉ khi không còn ứng viên đủ căn cứ hoặc đã trùng/deferred. GitHub Job Summary có điểm và trạng thái từng bài. Không đính kèm bài giả lập như bài thật. `state/state.json` giữ lịch sử, URL, topic identities, fingerprint, quota, cache, pending. Giữ state khi nâng cấp; nếu hỏng khôi phục bản commit tốt gần nhất. Git commit chỉ stage thư mục output/state/rejected/reports, không force-push; artifact fallback nếu push thất bại. Không tự xóa lịch sử.

## 6. Đăng bài Blogger thủ công

Xem `quality-report.md` và `research.json`, kiểm chứng các nguồn gốc, ngày phát hành, giá/giới hạn, điều kiện, ví dụ và prompt. Sửa các lỗi còn lại. Trong Blogger: New Post → nhập title từ metadata → Search Description → Permalink → Labels → HTML view → dán nội dung `article.html`. Preview desktop/mobile, kiểm tra link, bảng/code và nội dung. Chỉ Publish khi con người xác nhận. SEO title/slug/description là gợi ý; Blogger template có thể quyết định title tag và permalink thực tế. Không cam kết top Google/Bing. Tham khảo [Google helpful content](https://developers.google.com/search/docs/fundamentals/creating-helpful-content) và [spam policies](https://developers.google.com/search/docs/essentials/spam-policies).

## 7. Troubleshooting

| Lỗi | Cách xử lý |
|---|---|
| `FREE_TIER_CONFIRMED is missing or not true` | Kiểm tra Free Tier/no billing; thêm repository Variable đúng tên hoặc tick confirm_free_tier cho manual run. |
| Missing GEMINI_API_KEY | Tạo repository Secret đúng tên, không đưa key vào Variables/YAML. |
| Model review expired/invalid | Xem pricing & model documentation, sửa allowlist/ngày xác minh, chạy dry-run. |
| HTTP 404/503/429 | Xem model_attempts; model pool thử tuần tự theo quota từng model. Quota chung thực tế dừng; không chạy lại liên tục. |
| NO_QUALIFIED_TOPICS | Chạy discovery-only (0 request) và xem topic_decisions từng ứng viên; bổ sung nguồn liên quan; không hạ chất lượng chỉ để đủ số bài. |
| DEFERRED | Giữ nguyên state, chạy lại vào chu kỳ phù hợp; xem stage_progress để biết đã xong bước nào. |
| QUALITY_REJECTED | Xem research_reports/quality-report.md, không đăng bản rejected. |
| RATE_LIMITED/QUOTA_EXHAUSTED | Xem dashboard AI Studio và ledger Pacific; đợi chu kỳ quota thích hợp. |
| Git push failed | Xem policy nhánh/token, lấy artifact; không ghi đè state bằng file cũ. |
| Rejected article | Xem quality-report.md, lỗi claim/điểm sàn, nguồn và cấu trúc. |

## 8. Repo layout & QA

`src/model_quota.py` quota/pacing theo từng model; `src/config.py` cấu hình; `network.py` fetch bảo vệ URL; `collect.py` collector; `intelligence.py` scoring/duplicate; `selection.py` evidence-first shortlist và lý do quyết định; `research.py` dossier + brief validation; `schemas.py` schema; `ai.py` model pool/ledger; `editorial.py` validation/export; `main.py` orchestrator; `storage.py` state. `prompts/` tách hướng dẫn từng stage. `tests/` chạy trên CI không gọi Gemini. `docs/QA-REPORT.md` ghi kết quả thực tế và giới hạn. GitHub Actions và Gemini Free Tier đều có quota/điều kiện; không cam kết chi phí bằng 0 khi tài khoản billing enabled hoặc vượt hạn mức GitHub. Bản này không kiểm tra billing tự động và không sử dụng API trả phí làm fallback.
