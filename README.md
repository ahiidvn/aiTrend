# AI Trend & Blog Intelligence

> Nền tảng nghiên cứu AI và sản xuất bản thảo tiếng Việt cho **ahi.id.vn**. Gemini Developer API Free Tier × GitHub Actions × Blogger. Không server, không frontend, không database server và không tự động xuất bản.

## 1. Tổng quan

Ứng dụng thu thập dữ liệu từ RSS/Atom, trang công bố/changelog, GitHub REST repository search và Hacker News Algolia; trích xuất nội dung nguồn công khai, gom chủ đề bằng Gemini, xếp hạng, nghiên cứu, biên soạn, kiểm tra bằng chứng và xuất hai định dạng từ một nội dung chuẩn duy nhất. Không tạo bài khi thiếu căn cứ. Tất cả bài ở `output/` vẫn là **awaiting_human_review**.

Các loại bài: giới thiệu sản phẩm, phân tích tính năng, tin AI có phân tích, hướng dẫn, tips, so sánh, workflow, prompt guide, kiến thức evergreen, best practices. Phạm vi phát hiện gồm nền tảng/trợ lý AI, lập trình, sáng tạo, năng suất và công nghệ mới. Registry mặc định là điểm khởi đầu, không phải danh sách cố định; GitHub search hỗ trợ khám phá dự án mới.

## 2. Kiến trúc

```mermaid
flowchart TD
    A[GitHub Actions: lịch hoặc manual] --> B[Reserve request budget & push state]
    B --> C[Source registry + public collectors]
    C --> D[Extract & normalize evidence]
    D --> E[Gemini topic grouping / scoring / brief]
    E --> F{Qualified & not duplicate?}
    F -- No --> J[Execution report]
    F -- Yes --> G[Generate Vietnamese structured draft]
    G --> H[Evidence checks + Gemini editorial review]
    H --> I{Pass quality gate?}
    I -- Yes --> K[Markdown + Blogger HTML + JSON metadata]
    I -- No --> L[Bounded repair or rejected draft]
    K --> J
    L --> J
    J --> M[Persist history / quota / pending / Git commit]
```

| Module | Trách nhiệm |
|---|---|
| `src/config.py` | Pydantic config, allowlist model, score weights |
| `src/network.py` | HTTP(S), kiểm tra URL/DNS, pin IP, TLS, robots, redirects, timeout, giới hạn body |
| `src/collect.py` | RSS/Atom, JSON APIs, HTML extraction, ngày xuất bản/cập nhật, sitemap |
| `src/ai.py` | SDK, JSON Schema, retry, budget, cache, fallback, daily ledger |
| `src/intelligence.py` | Topic score, ID, fingerprint, cosine/Jaccard, duplicate |
| `src/schemas.py` | Topic, evidence mapping, Article, Review schema |
| `src/editorial.py` | Claim checks, SEO, quality gate, Markdown/HTML, source links, export |
| `src/storage.py` | Atomic file writes, path safety, state, secrets check |
| `src/main.py` | Orchestration, execution modes, status và report |

## 3. Cài đặt trên GitHub (không cần Local)

1. Giải nén ZIP. Tạo GitHub repository mới, dùng nhánh mặc định `main` (tên khác cũng được). Upload toàn bộ **nội dung bên trong** thư mục `ai-trend-blog-intelligence`, bao gồm `.github/`, `config/`, `prompts/`, `src/`, `state/`, `tests/` và các file gốc. Đảm bảo `.github/workflows/` nằm ngay tại root repository; trình upload có thể ẩn thư mục bắt đầu bằng dấu chấm.
2. Mở [Google AI Studio](https://aistudio.google.com/api-keys), tạo API key cho project **chưa bật billing**, đủ điều kiện Free Tier. Xem [rate limits của project](https://aistudio.google.com/rate-limit) và kiểm tra model được phép sử dụng.
3. GitHub → **Settings → Secrets and variables → Actions → Secrets → New repository secret**. Tên secret: `GEMINI_API_KEY`. Dán API key. Không đưa key vào file hoặc commit.
4. Tab **Variables → New repository variable**. Tên `FREE_TIER_CONFIRMED`, giá trị `true`. Đây là xác nhận của người vận hành rằng project Gemini không bật billing, không phải API tự xác minh trạng thái thanh toán. Không bật biến nếu không chắc chắn.
5. **Settings → Actions → General**: cho phép Actions chạy và cấp quyền `GITHUB_TOKEN` cần thiết để ghi repository (Read and write permissions nếu policy yêu cầu). Workflow generation yêu cầu `contents: write`, workflow test chỉ `contents: read`. Nhánh mặc định cần cho phép bot push; không tắt branch protection hoặc vượt policy tổ chức chỉ để chạy. Nếu cần PR-based publishing, phải sửa quy trình lưu state tương ứng.
6. Mở **Actions → Validate project (no Gemini quota) → Run workflow**. Sau khi test thành công, chạy **AI Trend & Blog Intelligence → Run workflow** với `dry-run`, sau đó `discovery-only`. Kiểm tra report, nguồn nào truy cập được và policy nguồn.
7. Tùy chọn chạy `smoke-test` để kiểm tra SDK, model và key bằng request thật (có tính quota). Sau đó chạy `full`, ban đầu đặt `max_articles=1` để kiểm tra chất lượng. Lịch mặc định tự động chạy hằng ngày 08:15 giờ Việt Nam.

Không có Blogger secret, OAuth hay Blogger API. Không cần PAT mặc định. `GITHUB_TOKEN` được GitHub cung cấp tự động.

## 4. Free Tier / model management

Tài liệu chính thức được kiểm tra ngày 28/12/2026 cho phép text input/output miễn phí trong Free Tier cho `gemini-helium` (primary) và `gemini-3.1-flash-lite` (fallback). Cả hai hỗ trợ structured output. Khả năng truy cập thực tế phụ thuộc project, khu vực và hạn mức tại thời điểm chạy. Không có cam kết mọi API key đều truy cập được. SDK dùng `client.models.generate_content` với `response_json_schema`, API vẫn được tài liệu SDK hỗ trợ; không dùng SDK `google-generativeai` cũ.

- `config/models.yaml`: allowlist có `verified_at`, URL pricing và model, chỉ cho phép `free_text: true`. Hết hạn kiểm tra sau 60 ngày: fail closed. Khi cập nhật, kiểm tra tài liệu chính thức và AI Studio, rồi chỉnh ngày xác minh/model. Không tự thêm model từ Models API vì danh sách model không chứng minh miễn phí.
- `config/settings.yaml`: ngân sách mặc định **12 requests/run**, **20 requests/day**, **4 requests/minute**, khoảng cách 16 giây, 32.000 input-token budget và 12.000 output-token budget. Đây là **giới hạn tự đặt của ứng dụng**, không phải hạn mức Google. Điều chỉnh thấp hơn hoặc bằng hạn mức thực tế của project/model.
- Có thể ghi đè bằng GitHub Repository Variables: `GEMINI_MODEL_PRIMARY`, `GEMINI_MODEL_FALLBACK`, `MAX_REQUESTS_PER_RUN`, `MAX_REQUESTS_PER_DAY`, `MAX_REQUESTS_PER_MINUTE`, `MAX_INPUT_TOKENS_PER_MINUTE`, `MAX_INPUT_TOKENS`, `MAX_OUTPUT_TOKENS`, `MAX_RETRIES`, `REQUEST_INTERVAL_SECONDS`.
- Quota ledger theo ngày America/Los_Angeles (Google reset RPD tại midnight Pacific). Workflow reserve budget và push state trước khi request. Mỗi attempt đều bị tính, cache hit không tính. Khi hoàn thành, hoàn lại phần reservation chưa dùng. Nếu bị hủy hoặc runner chết sau reservation, ngân sách bị giữ bảo thủ đến ngày kế tiếp. Không reset bằng cách đổi key.
- 429 báo hết quota ngày → block ngày đó; 429 không rõ loại → retry hữu hạn, sau đó dừng; 404 model → thử fallback đã xác minh; 401/403 → dừng, không tìm đường vòng. Không fallback model trả phí, không bật grounding, context cache của nhà cung cấp hoặc tool calling. Cache JSON theo hash ở repository.
- Input tokens được giới hạn bằng **ước lượng bảo thủ số byte UTF-8**, bao gồm schema và prompt; số token từ nhà cung cấp được báo cáo nếu có. Không thực hiện request `countTokens` riêng. SDK timeout 90 giây, retry nội bộ SDK đặt 1 attempt; retry do ứng dụng kiểm soát.
- Billing không thể được xác nhận tự động chỉ bằng API key. Giữ project Gemini không bật billing và không chia sẻ cùng project quota với workflow khác nếu muốn kiểm soát chi phí. Free Tier có thể sử dụng dữ liệu để cải thiện sản phẩm; chỉ gửi dữ liệu công khai cần thiết, không gửi khóa, dữ liệu riêng hoặc thông tin nhạy cảm.

## 5. Lịch và chế độ thực thi

`generate-articles.yml` chạy cron `15 1 * * *` (UTC), tương đương 08:15 Asia/Ho_Chi_Minh. GitHub có thể trì hoãn hoặc bỏ lượt chạy khi tải cao; workflow phải nằm trên nhánh mặc định. Chạy thủ công từ tab Actions.

| Mode | Network | Gemini | Repository |
|---|---|---|---|
| `dry-run` | Không | Không | Không commit; report artifact |
| `discovery-only` | Có | Không | Lưu trạng thái nguồn + báo cáo danh sách evidence |
| `full` | Có | Có | Lưu bài, rejected, state, report |
| `smoke-test` | Chỉ Gemini | Có, nhỏ và giới hạn | Lưu ledger và report |

Inputs: `max_articles` (trống = 2, 1–10), `category` (key trong categories.yaml hoặc trống), `product`, `topic`. Target product/topic là bộ lọc trên dữ liệu thực tế đã thu thập, không phải truy vấn toàn bộ Internet. Không có nguồn đủ thì không tạo bài.

Mặc định: lookback 7 ngày, min topic score 75/100, quality score 85/100, tối đa 30 evidence ứng viên, 2 bài ready/run, tối đa 1 lần repair. Sửa file YAML để thay đổi các giá trị. Điều chỉnh lịch trực tiếp trong workflow.

## 6. Quản lý nguồn dữ liệu

Thêm/sửa `config/sources.yaml`. Mỗi nguồn có `id`, `name`, `url`, `type` (`feed`, `links`, `github`, `hn`), `category`, `language`, `reliability` (0–100), `priority` (0–10), `official`, `enabled`, `interval_hours`. `links` cần `link_pattern` regex đường dẫn. `github` sử dụng public repo search với chủ đề artificial-intelligence, thời gian tạo và stars; stars/points là tín hiệu tại thời điểm truy cập, không phải search volume. `hn` sử dụng public Algolia search. Registry ban đầu có 15 nguồn, gồm OpenAI, Google AI, DeepMind, Hugging Face, GitHub, VS Code, Ollama, Anthropic, Cursor, HN, Simon Willison, ElevenLabs, Canva và Microsoft.

Chạy `discovery-only` để xác minh endpoint và kiểm tra `reports/*.json`. Kiểm tra Terms of Service và robots của từng nguồn trước khi bật. Hệ thống kiểm tra robots tự động theo từng origin, nếu không xác minh được thì bỏ qua; không bypass CAPTCHA/paywall, không thực thi JavaScript, không scrape bằng credentials. Link từ registry được giới hạn và retry hữu hạn. Một nguồn lỗi không dừng toàn bộ; không tự tạo RSS giả. Các feed được chọn từ địa chỉ công khai đã được ghi nhận hoặc endpoint GitHub Atom chuẩn; live HTTP chưa được xác nhận trong môi trường bàn giao. Tùy nguồn, nội dung có thể thay đổi cấu trúc hoặc yêu cầu JS, khiến extraction bị bỏ qua. Có thể thêm nguồn documentation/release notes bằng `links` hoặc feed tương ứng.

Evidence lưu ID, canonical URL, title, ngày xuất bản, cập nhật, ngày truy cập, source và reliability. Event date/release status được tách riêng trong brief và được reviewer đối chiếu. Chỉ lưu metadata và trích đoạn bằng chứng ngắn, không archive nguyên văn bài nguồn. Địa chỉ email và token thường gặp được loại khỏi phần text; không sử dụng nguồn chứa thông tin cá nhân nhạy cảm. Nguồn có thể lỗi về tính chính xác; official không đồng nghĩa độc lập.

## 7. Output và Blogger

```text
output/YYYY-MM-DD/product-slug/article-slug/
├── article.md          # YAML metadata + Markdown hoàn chỉnh
├── article.html        # Blogger HTML fragment, không H1, không JS
├── metadata.json       # title, SEO, permalink, labels, keywords, dates...
├── research.json       # topic/brief, claim mapping, excerpt ngắn, limitations
├── sources.json        # source metadata, không lưu toàn bộ bài nguồn
└── quality-report.json # điểm, review, lỗi, human_reviewed=false
```

`rejected/` chứa JSON draft và báo cáo, **không có article.html hoặc article.md ready**. `reports/` chứa báo cáo lần chạy. `state/state.json` chứa cache hữu hạn, lịch sử, nguồn đã xử lý, pending, quota. Dữ liệu state phải được giữ lại giữa lần chạy. Không sửa/xóa state để lách quota. `output/` giữ toàn bộ lịch sử, không tự xóa bài.

### Đăng lên Blogger

1. Mở folder bài trong `output/`; đọc `quality-report.json` và `research.json`, kiểm tra nguồn có còn đúng và các tính năng/giá/ngày đã xác minh.
2. Trong Blogger → New Post, nhập `title` từ `metadata.json`. `seo_title` là gợi ý biên tập, Blogger thường dùng title của post.
3. Nhập Search Description từ `description`; thiết lập Custom Permalink từ `slug` nếu phù hợp; Labels từ `blogger_labels`.
4. Mở `article.html` ở dạng raw, sao chép toàn bộ fragment, dán vào chế độ HTML của Blogger (không phải view Compose).
5. Preview desktop/mobile; kiểm tra code, heading, bảng, liên kết, metadata, chính sách và thông tin thực tế. Điều chỉnh theo giao diện template. Nếu chủ website thực hiện test thật, bổ sung trải nghiệm gốc bằng chứng thật; không giả mạo.
6. Sau khi người biên tập duyệt, xuất bản thủ công. Không đánh dấu đã duyệt hoặc đã publish tự động. Có thể giữ thông tin về cách nội dung được AI hỗ trợ như trong bài.

HTML render từ Markdown bằng `markdown-it-py`, allowlist sanitizer và kiểm tra text consistency. H1 chỉ xuất hiện trong Markdown để đọc độc lập. Bảng/code có overflow wrapper tối thiểu; không chèn CSS global, script, iframe, hình ảnh hoặc framework. Nội dung hiển thị thực tế phụ thuộc Blogger template và trình biên tập.

## 8. Chất lượng, SEO và chống trùng

Topic score: mới 20, xu hướng 15, hữu ích 20, search intent 15, độ tin cậy 15, khác biệt 10, chiều sâu 5. Quality score: chính xác 20, nguồn 15, chiều sâu 15, hữu ích 15, nguyên bản 10, SEO 10, tiếng Việt 10, định dạng 5. Điểm là rubric nội bộ, **không phải điểm Google**. AI topic ranking và editorial review có kiểm soát bằng mã nguồn, không bịa số liệu search volume/keyword difficulty. Khi thiếu nguồn chính thức, yêu cầu ít nhất hai registry nguồn khác nhau; ưu tiên nguồn chính thức.

Claim mapping bắt buộc đối với các tuyên bố quan trọng, ID phải tồn tại và đoạn trích phải là chuỗi liên tục nguyên văn (tối đa 20 từ). Reviewer riêng kiểm tra các claim không được hỗ trợ, trải nghiệm giả, số liệu, SEO, tính nguyên bản. Các kiểm tra cứng: schema, trích dẫn, metadata, heading, URL, placeholder, độ dài tối thiểu, đoạn sao chép 20 từ liên tiếp, duplicate, sanitization và tính nhất quán Markdown/HTML. Điểm thấp hoặc hard failure → repair có giới hạn rồi reject. Đây là bộ lọc hỗ trợ, không thay thế fact-check của con người; việc excerpt có trong nguồn không chứng minh claim đúng hoặc đủ ngữ cảnh.

Fingerprint SHA-256 / 4-gram Jaccard, cosine title similarity, product/event/feature/intent IDs và slug history ngăn trùng. Topic của sản phẩm cũ vẫn có thể được chọn khi có sự kiện/góc mới, không ghi đè bài đã tạo. Internal linking dùng sitemap của ahi.id.vn, so khớp từ khóa với slug và kiểm tra URL thực tế; không tạo link giả. Đây là heuristic, không phải phân tích semantic embeddings hay keyword cannibalization toàn website đầy đủ.

Google Search Central khuyến nghị nội dung people-first, có giá trị nguyên bản và kiểm tra AI-generated content trước khi xuất bản; không sản xuất hàng loạt chỉ để thao túng thứ hạng. Hệ thống không đảm bảo top Google. Search description 140–155 và SEO title 50–65 chỉ là mục tiêu biên tập. Bài ngắn hơn khuyến nghị được cảnh báo thay vì padding.

## 9. Báo cáo, lỗi và vận hành

Mỗi lần pipeline thực thi có `reports/<run-id>-<attempt>.json` và Job Summary: thời gian, status, nguồn thành công/lỗi, chủ đề phát hiện/chọn/trùng/loại, số bài, quality gate, model, requests, token usage, cache, remaining configured budget, warnings/errors/output paths. `SUCCESS`, `PARTIAL_SUCCESS`, `NO_QUALIFIED_TOPICS`, `RATE_LIMITED`, `QUOTA_EXHAUSTED`, `CONFIG_ERROR`, `FAILED`, `DRY_RUN`, `DISCOVERY_ONLY`. Workflow thất bại khi lỗi cấu hình/pipeline nghiêm trọng; preflight lỗi có thể chỉ xuất hiện trong log. Rate limits/budget exhausted là trạng thái dừng an toàn, không gọi vô hạn. Pending refs được fetch lại trong lần sau. Một số trạng thái không có bài không phải lỗi.

| Vấn đề | Xử lý |
|---|---|
| 401/403 | Kiểm tra secret, project, Free Tier eligibility; không in key. |
| 404 model | Kiểm tra pricing/model allowlist; fallback đã xác minh. |
| 429 | Kiểm tra AI Studio, giảm ngân sách, chờ ngày quota Pacific mới nếu hết RPD. |
| 400/JSON sai/truncated | Kiểm tra schema, model hỗ trợ structured output, token budget; invalid response retry hữu hạn. |
| RSS / robots / 403 nguồn | Xem warning; tắt nguồn hoặc thay bằng endpoint công khai được phép. |
| No qualified topics | Bình thường nếu nguồn không đủ, ngưỡng cao hoặc trùng. Không ép tạo bài. |
| Git push bị chặn | Kiểm tra quyền bot và branch policy; workflow không force push; artifact fallback khi thất bại. |
| Corrupted state | Khôi phục state gần nhất hợp lệ trong Git, không reset quota tùy tiện. |
| Workflow bị hủy | Budget đã reserve vẫn bị giữ bảo thủ; lần sau tiếp tục với state đã commit. |
| Model verification expired | Kiểm tra tài liệu pricing/model hiện tại rồi cập nhật ngày và allowlist. |

Concurrency group chỉ cho một workflow generation cùng ghi state trên repository; không chạy một workflow độc lập khác ghi state hoặc chỉnh state trong lúc đang chạy. Git push conflict chỉ retry bằng clean rebase, không tự ghi đè conflict. GitHub-hosted Ubuntu runner có timeout 35 phút; validation 10 phút. Repo công khai trên standard runner có free usage theo chính sách GitHub; repo private có hạn mức phút/storage tùy gói và có thể phát sinh phí. Kiểm tra [billing and usage](https://docs.github.com/en/actions/concepts/billing-and-usage) và thiết lập spending limit phù hợp; không đảm bảo chi phí GitHub luôn bằng 0. Artifact chỉ upload khi dry-run hoặc job thất bại để giảm storage; retention 7 ngày. Repository lưu output/state có thể tăng kích thước, hãy quản lý retention theo nhu cầu biên tập.

## 10. Bảo mật và giới hạn

- Nguồn Internet là dữ liệu không tin cậy; prompt guard không thực thi chỉ dẫn nguồn, không có tool execution. Schema, source ID, excerpt validation và sanitizer giảm nguy cơ nhưng không thể bảo đảm chống mọi prompt injection. Không chạy mã lấy từ nguồn.
- SSRF: URL HTTP(S) giới hạn port, không credential/IP literal/private hostname; kiểm tra tất cả kết quả DNS, pin IP khi kết nối, TLS hostname verification, kiểm tra lại redirect; từ chối HTTPS downgrade. Robots được kiểm tra; nếu robots bị redirect, unavailable hoặc crawl delay quá dài thì bỏ nguồn bảo thủ. Không có browser automation.
- Git state/cache có thể chứa bản thảo chưa được kiểm duyệt, tiêu đề, URL và đoạn trích ngắn; cân nhắc repo private nếu chưa muốn công bố draft. Không lưu nguyên văn toàn bộ trang nguồn. Không sử dụng API trả phí bắt buộc, không gửi key vào model prompt. Không xem repository public là nơi lưu dữ liệu cá nhân.
- Search discovery bị giới hạn bởi nguồn công khai và khả năng truy cập; không có dịch vụ search volume, crawler Internet tổng quát, Product Hunt/Reddit API mặc định hay kiểm tra sản phẩm bằng thao tác thực tế. HN và GitHub là tín hiệu bổ sung. Evergreen dựa trên bằng chứng hiện có; không đảm bảo tìm được mọi công cụ hoặc xu hướng. Tính năng thu thập pricing/availability phụ thuộc nguồn; thiếu dữ liệu phải bỏ claim.
- Model pricing và quota thay đổi; allowlist cần kiểm tra định kỳ. Không tự động xác minh billing, không gọi live API trong CI. Một số nguồn chưa kiểm tra live trong môi trường bàn giao. Không thể cam kết hệ thống chính xác tuyệt đối hoặc Blogger template tương thích 100% mà chưa preview.
- Dependencies dùng khoảng version tương thích thay vì lock hash toàn bộ vì môi trường bàn giao không truy cập PyPI; workflow cài đặt và `pip check`. Để tăng supply-chain reproducibility, có thể chốt versions/hash sau khi workflow đầu tiên chạy thành công. Actions tham chiếu major version chính thức, không pin SHA trong bản này.

## 11. Kiểm thử và tài liệu tham chiếu

Workflow `validate-project.yml` kiểm tra compile, cấu hình, pip check và pytest dùng mock API; không sử dụng Gemini secret. Xem `docs/QA-REPORT.md` để biết kiểm thử thật đã thực hiện và những phần còn phải xác minh trên GitHub.

Tài liệu kiểm tra ngày 28/12/2026:

- [Gemini models](https://aistudio.google.com/docs/models), [pricing](https://aistudio.google.com/docs/pricing), [rate limits](https://aistudio.google.com/docs/rate-limits), [structured outputs](https://aistudio.google.com/docs/structured-output), [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/).
- [GitHub Actions workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), [scheduled workflow events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows), [billing](https://docs.github.com/en/actions/concepts/billing-and-usage), [public repository search REST API](https://docs.github.com/en/rest/search/search).
- [Google people-first content](https://developers.google.com/search/docs/fundamentals/creating-helpful-content), [AI-generated content](https://developers.google.com/search/docs/fundamentals/using-gen-ai-content), [spam policies](https://developers.google.com/search/docs/essentials/spam-policies).

**Reliability > Content Quality > Factual Accuracy > Reader Value > Maintainability > Free Tier Efficiency > SEO Performance > Quantity.**
