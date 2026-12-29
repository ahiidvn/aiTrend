# AI Trend & Blog Intelligence v2.2.1 — Editorial Value & API Recovery

Nền tảng nghiên cứu công nghệ AI và biên tập bài tiếng Việt cho **ahi.id.vn**, vận hành trên GitHub Actions bằng Gemini Developer API Free Tier. Không có server, frontend, database server hay tự động xuất bản Blogger. Đây là công cụ hỗ trợ biên tập; mọi bài đạt ngưỡng vẫn cần con người kiểm tra trước khi đăng.

## Latest update: v2.2.1

This cumulative update retains the v2.2 editorial policy and fixes API-response recovery, persistent model cooldown, and request-budget visibility. See [API-RECOVERY-v2.2.1.md](docs/API-RECOVERY-v2.2.1.md) for incident diagnosis, deployment, model-order trial and test results (118/118 passed offline). Preserve production state and configuration. The app's daily budget follows Pacific midnight, not local midnight in Vietnam. A successful workflow invocation does not necessarily mean a completed article; check the execution report.

## Previous update: v2.2

**Existing v2.1/v2.1.1 repository:** extract the editorial upgrade ZIP into the repository root, preserving your production config, model order, quota, state and output. Includes CI isolation hotfix, shared editorial rules, content-type-specific contracts, grounded research context, mandatory revision, explainable 100-point rubric, eight independent score floors, reader-value hard gates, and SEO/content audits. No new dependencies or mandatory API stages. See [EDITORIAL-v2.2.md](docs/EDITORIAL-v2.2.md) for the exact upgrade procedure, limitations and quality thresholds. See [QA-v2.2.md](docs/QA-v2.2.md) for the latest test results. Earlier v2.1 instructions below remain historical context; the latest upgrade instructions take precedence.

## 1. Nâng cấp v2.0 → v2.1

Hai báo cáo 52439672487-1 và 52442512862-1 ghi nhận 46/45 dữ liệu thu thập, 27/31 nguồn thành công, 0 chủ đề được chọn, 0 bài; 17/19 request thất bại. Chưa đến bước Research Brief, viết hoặc chấm điểm. V2.0 không ghi lý do từng ứng viên nên không thể kết luận chính xác ngưỡng nào đã loại từng chủ đề.

**Khuyến nghị cho repository đang chạy v2.0:** giải nén gói `AI-Trend-Blog-Intelligence-v2.1-upgrade.zip` trực tiếp vào root repository, commit các file thay đổi. Gói upgrade không chứa state, output, rejected, reports, models.yaml hoặc sources.yaml; giữ nguyên lịch sử, quota, nguồn và danh sách model tùy chỉnh. File `config/settings.yaml` được cập nhật: hợp nhất các tùy chỉnh trước khi commit. Giữ `FREE_TIER_CONFIRMED` và `GEMINI_API_KEY`. Nếu có variable `MAX_RETRIES`, đặt 0 hoặc xóa để dùng mặc định. Chạy Validate project rồi `discovery-only` xem `topic_decisions`. Khi ngân sách còn đủ, chạy `full` với `max_articles=1`; không xóa ledger quota hoặc tăng quota tùy tiện. Gói ZIP đầy đủ dùng khi cài mới hoặc khi cần thay thế toàn bộ mã nguồn.

### Khắc phục cũ từ v1

Log `Reserve and persist request budget before live calls` với `FREE_TIER_CONFIRMED:` trống và `GEMINI_API_KEY: ***` thường là lỗi thiếu xác nhận Free Tier. Bản v1 chỉ in tên ngoại lệ; v2 thêm preflight trước khi reserve, thông báo đúng tên biến và cách sửa, không in secret. Những GitHub Variables tùy chọn để trống sẽ dùng YAML mặc định.

**Nếu đang có repository v1:** giải nén ZIP, chép đè `.github/`, `config/`, `prompts/`, `src/`, `tests/`, `docs/`, `README.md`, `.gitignore`, `requirements*.txt`. Giữ nguyên `state/state.json`, `output/`, `rejected/`, `reports/` của repository đang chạy; không ghi đè chúng bằng dữ liệu trống trong ZIP. Sao lưu state trước nâng cấp. Schema state v1 vẫn được đọc; `model_blocks`, `model_health` và `editorial_rejections` được thêm khi cần. Xóa các repository variables `GEMINI_MODEL_PRIMARY` và `GEMINI_MODEL_FALLBACK` cũ (v2 bỏ qua chúng). Nếu đã tùy chỉnh nguồn hoặc ngưỡng, hợp nhất thay đổi của bạn vào YAML v2. Commit lên nhánh mặc định và chạy Validate project. Không chạy đồng thời workflow cũ và mới.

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
- gemini-helium
- gemini-4-hydrogen
- gemini-3.8-flash
- gemini-3.6-flash
- gemini-3-flash-preview
- gemini-3.5-flash-lite
- gemini-3.1-flash-lite
```

Danh sách theo yêu cầu người dùng. Các bảng Standard pricing được đối chiếu ngày 29/12/2026: 7 model có Free Tier input/output; khả năng truy cập, hỗ trợ structured output và quota thực tế còn tùy project. `allowlist` lưu ngày kiểm tra và link tài liệu. Để đổi thứ tự/chọn một tập con mà không commit code, dùng repository variable `GEMINI_MODELS` (chuỗi phân cách dấu phẩy). Để bổ sung ID mới, xác minh pricing, quyền truy cập và structured generation, thêm vào `allowlist` với `verified_at`, `free_text: true`, đường dẫn pricing/model, rồi cập nhật `order`. Không tự thêm model trả phí; không dùng việc một model xuất hiện trong Models API làm bằng chứng miễn phí. Sau 60 ngày (cấu hình), phải xác minh lại danh sách. Không dùng alias tự động đổi giá mà chưa xác minh.

Adapter duyệt danh sách theo thứ tự cho từng request, sau khi kiểm tra cache của tất cả model. HTTP 503/504 chuyển ngay model kế (không lặp 3 lần), ghi cooldown 45 phút vào state; model không tồn tại/không hỗ trợ hoặc lỗi tạm thời sau bounded retries cũng được bỏ qua trong lượt chạy. Timeout client 150 giây. `max_retries` mặc định 0; có thể tùy chỉnh cho các lỗi khác. Nếu 429 nêu rõ quota ngày thuộc model, chặn model đó đến nửa đêm Pacific và chuyển model kế; nếu quota project/chung hoặc không xác định được phạm vi quota ngày thì dừng. 401/403 chung dừng cấu hình; không xoay API key, không tăng tier, không dùng Google Search Grounding hoặc tools trả phí. Tất cả request, retry và model switch chia sẻ một ngân sách ứng dụng; không giả định có thể cộng dồn toàn bộ hạn mức từng model.

`config/settings.yaml` mặc định 18 request/run, 24 request/day, 4 RPM, cách 16 giây, input budget 90.000, TPM budget 100.000, output tối đa 16.000. Input token được ước lượng bảo thủ bằng số byte, không phải token chính thức. Đây là **giới hạn nội bộ**, không phải quota Google; điều chỉnh xuống theo project thực tế. Có thể ghi đè `MAX_REQUESTS_PER_RUN`, `MAX_REQUESTS_PER_DAY`, `MAX_REQUESTS_PER_MINUTE`, `MAX_INPUT_TOKENS_PER_MINUTE`, `MAX_INPUT_TOKENS`, `MAX_OUTPUT_TOKENS`, `MAX_RETRIES`, `REQUEST_INTERVAL_SECONDS`. GitHub Actions đặt trước ngân sách, commit state trước khi gọi thật, hoàn phần chưa dùng sau khi kết thúc; nếu runner bị dừng bất thường giữ reservation bảo thủ. Cache theo model+prompt+schema được kiểm tra trước khi gọi live. Các giai đoạn đã hoàn thành có thể được tái sử dụng khi tiếp tục topic pending nếu nguồn, nội dung, model và cấu hình liên quan vẫn khớp. Khi bằng chứng thay đổi, các giai đoạn liên quan được tính lại. Không bảo đảm phục hồi nếu runner bị hủy trước khi commit state. API key chỉ lấy từ secret, không xuất vào log/article/state.

## 4. Pipeline Editorial Research v2.1

```mermaid
flowchart TD
 A[Preflight + quota reservation] --> B[31 source configurations]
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
| Tính nguyên bản | 10 | — |
| SEO/Search Intent | 10 | — |
| Tiếng Việt | 10 | — |
| Định dạng | 5 | — |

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
| HTTP 404/503/429 | Xem model_attempts; model pool thử tuần tự trong ngân sách. Quota chung/hết budget dừng; không chạy lại liên tục. |
| NO_QUALIFIED_TOPICS | Chạy discovery-only (0 request) và xem topic_decisions từng ứng viên; bổ sung nguồn liên quan; không hạ chất lượng chỉ để đủ số bài. |
| DEFERRED | Giữ nguyên state, chạy lại vào chu kỳ phù hợp; xem stage_progress để biết đã xong bước nào. |
| QUALITY_REJECTED | Xem research_reports/quality-report.md, không đăng bản rejected. |
| RATE_LIMITED/QUOTA_EXHAUSTED | Xem dashboard AI Studio và ledger Pacific; đợi chu kỳ quota thích hợp. |
| Git push failed | Xem policy nhánh/token, lấy artifact; không ghi đè state bằng file cũ. |
| Rejected article | Xem quality-report.md, lỗi claim/điểm sàn, nguồn và cấu trúc. |

## 8. Repo layout & QA

`src/config.py` cấu hình; `network.py` fetch bảo vệ URL; `collect.py` collector; `intelligence.py` scoring/duplicate; `selection.py` evidence-first shortlist và lý do quyết định; `research.py` dossier + brief validation; `schemas.py` schema; `ai.py` model pool/ledger; `editorial.py` validation/export; `main.py` orchestrator; `storage.py` state. `prompts/` tách hướng dẫn từng stage. `tests/` chạy trên CI không gọi Gemini. `docs/QA-REPORT.md` ghi kết quả thực tế và giới hạn. GitHub Actions và Gemini Free Tier đều có quota/điều kiện; không cam kết chi phí bằng 0 khi tài khoản billing enabled hoặc vượt hạn mức GitHub. Bản này không kiểm tra billing tự động và không sử dụng API trả phí làm fallback.
