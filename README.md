# aHí Editorial Intelligence

**Automated Content Discovery, Research, AI Editorial & SEO Engine** cho [ahi.id.vn](https://www.ahi.id.vn)

> *Tôi viết mình vào những điều biết chạy.*
>
> Không tạo ra nhiều bài viết nhất — tạo ra những bài viết **đáng đọc nhất**, có giá trị khác biệt và mang dấu ấn biên tập của aHí.

aHí Editorial Intelligence hoạt động như một tòa soạn công nghệ thu nhỏ chạy hoàn toàn trên GitHub Actions: phát hiện chủ đề nổi bật trong 24 giờ qua từ hàng chục nguồn uy tín, xếp hạng bằng tín hiệu thật (không bịa lượt xem), nghiên cứu đa nguồn có kiểm chứng, viết bài tiếng Việt qua 7 giai đoạn biên tập, kiểm duyệt bằng Python kết hợp AI reviewer và xuất **bản nháp** sẵn sàng cho Blogger. Đây **không** phải công cụ sao chép, dịch hay "spin" bài báo.

Mặc định **miễn phí**: không cần VPS, database server hay dịch vụ trả phí; AI chỉ dùng Google Gemini API ở free tier (không bật billing = không phát sinh phí).

> 📊 **Bảng tin biên tập:** [output/README.md](output/README.md) — bài mới, điểm chất lượng, thông tin đăng Blogger và lịch sử chạy, tự cập nhật sau mỗi lần chạy. Cài đặt: [HUONG-DAN-CAI-DAT.md](HUONG-DAN-CAI-DAT.md).

---

## Mục lục

1. [Tính năng](#1-tính-năng)
2. [Kiến trúc tổng thể](#2-kiến-trúc-tổng-thể)
3. [Sơ đồ hoạt động](#3-sơ-đồ-hoạt-động)
4. [Cấu trúc thư mục](#4-cấu-trúc-thư-mục)
5. [Tạo GitHub repository](#5-tạo-github-repository)
6. [Thiết lập AI API keys & Free Tier](#6-thiết-lập-ai-api-keys--free-tier)
7. [Cấu hình GitHub Secrets & Variables](#7-cấu-hình-github-secrets--variables)
8. [Chạy local](#8-chạy-local)
9. [Chạy GitHub Actions](#9-chạy-github-actions)
10. [Thêm / chỉnh nguồn dữ liệu](#10-thêm--chỉnh-nguồn-dữ-liệu)
11. [Chỉnh sửa phong cách aHí](#11-chỉnh-sửa-phong-cách-ahí)
12. [Dashboard](#12-dashboard)
13. [Dùng nội dung trong Blogger](#13-dùng-nội-dung-trong-blogger)
14. [Quality Gate & quy tắc biên tập](#14-quality-gate--quy-tắc-biên-tập)
15. [Kiểm tra quota, log và lỗi](#15-kiểm-tra-quota-log-và-lỗi)
16. [Lưu trữ & chống trùng lặp](#16-lưu-trữ--chống-trùng-lặp)
17. [Bảo mật](#17-bảo-mật)
18. [Kiểm thử](#18-kiểm-thử)
19. [Giới hạn kỹ thuật & chi phí](#19-giới-hạn-kỹ-thuật--chi-phí)
20. [Bản quyền & trách nhiệm biên tập](#20-bản-quyền--trách-nhiệm-biên-tập)

---

## 1. Tính năng

| Nhóm | Chi tiết |
|---|---|
| **Content Discovery** | 50 nguồn đã kiểm tra thực tế (44 bật): OpenAI, Google, DeepMind, Anthropic (sitemap), Hugging Face, Microsoft Research, NVIDIA, TechCrunch, The Verge, WIRED, Ars Technica, MIT Tech Review, Smashing Magazine, CSS-Tricks, web.dev, Chrome Developers, MDN, Codrops, A List Apart, Google Search Central, Blogger Blog, SEJ, GitHub (Search API, Blog, Changelog), Hacker News (Algolia API), DEV, freeCodeCamp, Python, Node.js, React, Product Hunt, Reddit (OAuth), Google Trends, Tinh tế, GenK, Tuổi Trẻ, Thanh Niên, Dân trí… Thứ tự ưu tiên: Official API → RSS/Atom → JSON-LD → Sitemap → HTML. |
| **Thu thập có đạo đức** | User-Agent rõ ràng, robots.txt (RFC 9309, crawl-delay), rate limit theo domain, cache ETag/Last-Modified, timeout, exponential backoff, giới hạn dung lượng, **không** vượt paywall/CAPTCHA/đăng nhập, chống SSRF. |
| **Trend Intelligence** | Trend Score 100 điểm (Popularity 30 · Freshness 20 · Relevance 15 · Authority 10 · Coverage 10 · Practical 10 · Search Demand 5), chuẩn hóa tương tác **theo từng nền tảng**, phân bổ lại trọng số khi thiếu tín hiệu, ghi `data_completeness`, gom Topic Cluster (gộp cả tin cùng sự kiện khác ngôn ngữ), chọn **tối đa 3** chủ đề (không độn chủ đề yếu) cùng tối đa `ranking.selection.reserve_size` chủ đề dự phòng (mặc định 7; chỉ được nghiên cứu khi chủ đề trước bị loại/thiếu nguồn). Phân loại cần **từ khóa neo** (từ chung chung như "why", "câu chuyện", "ứng dụng" không đủ); loại listicle, truyện hư cấu, bài quảng cáo/PR giải thưởng/hội thảo trực tuyến ("[Webinar]"), trang bán hàng, repo spam; ưu tiên chủ đề **nghiên cứu được** (nhiều nhà xuất bản độc lập có toàn văn, nguồn chính thức). |
| **Code & prompt mẫu** | Bài về Prompt AI, lập trình, thiết kế web, hướng dẫn kỹ thuật: trích **nguyên văn** code/prompt/cấu trúc kỹ thuật từ nguồn (giữ cú pháp, thụt lề, ký tự đặc biệt, ngôn ngữ — kể cả trang dùng Prism/highlight.js/Shiki/GitHub), gán mã `C1…Cn` kèm nguồn và **giấy phép**. AI chỉ chèn `[[CODE:Cn]]`; Python thay bằng đúng từng byte code gốc + dòng ghi nguồn — **chỉ khi giấy phép cho phép** (CC0, MIT, Apache-2.0, BSD, CC-BY…); không rõ giấy phép → Writer bắt buộc tự xây dựng ví dụ tương đương. Code AI tự gõ trùng mẫu không được phép → chặn. |
| **Research Engine** | 3–8 nguồn/chủ đề: bài trong cụm, liên kết gốc trong bài (tài liệu chính thức, repo, release notes, văn bản pháp lý, báo uy tín), **liên kết trong README của repo chủ đề** (tài liệu/prompt/quy tắc của chính repo đọc qua GitHub contents API, đặc tả và tài liệu dự án được dẫn tới; repo bên thứ ba chỉ là tài liệu tham khảo, tối đa 2), **luồng bình luận Hacker News** của tin (nguồn ý kiến đồng thuận/trái chiều — không bao giờ dùng để xác nhận dữ kiện), HN Algolia, GitHub Search (chỉ repo liên quan tới thực thể của chủ đề; repo chỉ là "nguồn chính thức" khi chủ sở hữu đúng là đơn vị đó), **tìm bài của các báo khác về cùng sự việc** (Bing News RSS — miễn phí, không cần key; chỉ nhận bài trùng ≥ 40% từ tiêu đề, đăng trong khoảng 14 ngày trước tới 3 ngày sau tin gốc; bỏ trang tổng hợp như MSN/BaoMoi), web search tùy chọn (Brave/SearXNG). Tối đa 4 nguồn của cùng một nhà xuất bản; **trang web, GitHub và Hugging Face của cùng một tổ chức/tác giả tính là một nguồn độc lập**. Source Registry `S1…Sn`, phân loại nguồn, provenance, đoạn trích ngắn; phân biệt nguồn **toàn văn** (≥ 60 từ đã tải được) với nguồn **chỉ có siêu dữ liệu** (tóm tắt RSS, trang bị chặn). |
| **Gemini AI (free tier)** | Chỉ Google Gemini API, 7 model theo thứ tự ưu tiên (`gemini-helium` → … → `gemini-3.1-flash-lite`). Router theo dõi quota từng model, giãn request theo RPM/TPM, tự chuyển model khi hết hạn mức/quá tải; CostGuard chặn mọi cấu hình không phải free tier. |
| **Editorial Pipeline** | 7 stage (Topic Analyst → Researcher → Editorial Strategist → Expert Writer → Critical Reviewer → SEO Editor → Quality Gate), prompt chuẩn hóa chặt cho model miễn phí (mẫu JSON gọn, quy tắc đánh số, danh sách tự kiểm tra), chế độ `economy` gộp stage vẫn giữ đầu ra có cấu trúc riêng, sửa bài tối đa 2 lần, viết theo phần khi provider giới hạn token. |
| **Nội dung nguyên bản** | Tuyến **Tin mới trong ngày** chỉ chọn chủ đề có **diễn biến mới trong 24 giờ qua**; Topic Analyst loại tin cũ "hâm nóng" (`is_new_today`). Các tuyến kiến thức/hướng dẫn chỉ nhận nguồn trong 7 ngày, nội dung còn đúng và chưa được aHí viết. Strategist dựng **luận điểm riêng + bản đồ lập luận** (≥ 3 đóng góp nguyên bản); Writer viết theo lập luận, phần thuật lại tin ≤ 1/4 bài; Critical Reviewer đối chiếu với trích đoạn nguồn để phát hiện **diễn đạt lại/dịch lại**; Python đo tỷ lệ đoạn phân tích, mức phụ thuộc một nguồn, kiểu mở bài "đưa tin". |
| **Tuyến nội dung** | 5 tuyến trong `config/tracks.yaml`: **Tin mới trong ngày** (luôn giữ 1 suất/lần chạy) · **Thủ thuật Blogger template** (giao diện, tính năng, XML/CSS/JS) · **Prompt AI & Tự động hóa** (prompt, công cụ, flow, ứng dụng) · **Kỹ thuật & Kiến thức lập trình** · **Góc nhìn aHí** (bài quan điểm về chủ đề đang được bàn luận rộng). 2 suất còn lại xoay vòng theo tuyến có ít bài nhất trong ngày; mỗi tuyến có định hướng và **tiêu chí bắt buộc** riêng được đưa vào mọi giai đoạn biên tập và được reviewer chấm — chỉ cộng thêm yêu cầu, không nới tiêu chuẩn chung. Xem [mục 10](#10-thêm--chỉnh-nguồn-dữ-liệu). |
| **Trích dẫn cuối bài** | Bài hoàn chỉnh **không đánh dấu nguồn từng ý** — chỉ có mục "Nguồn tham khảo" ở cuối bài. Mã nội bộ `[S#]` chỉ dùng trong quá trình kiểm chứng và được lưu dạng `citation_map` trong `research.json` để biên tập viên tra lại. |
| **SEO** | Tiêu đề (45–65 ký tự khuyến nghị), slug tiếng Việt (`đ→d`), meta description **140–149 ký tự đo bằng Python sau NFC**, keywords, search intent, liên kết nội bộ **chỉ từ bài thật** trên ahi.id.vn. |
| **Chống trùng lặp** | Canonical URL, tiêu đề chuẩn hóa, slug, SHA-256, SimHash, TF-IDF cosine, embeddings đa ngôn ngữ (tùy chọn), event fingerprint, thực thể; so với lần chạy hiện tại, 3 ngày gần nhất, toàn bộ lịch sử và bài trên ahi.id.vn; phân biệt **bài cập nhật**; không viết lại **cùng chủ đề hẹp** (ví dụ "WebMCP") đã có bài trong `deduplication.narrow_repeat_days` ngày (mặc định 5) trừ khi có phiên bản/diễn biến mới; chủ đề bị Topic Analyst loại chỉ bị chặn trong `deduplication.rejected_expiry_days` ngày (mặc định 14), bài đã viết bị chặn vĩnh viễn. |
| **Đầu ra** | `article.md`, `article.html` (Blogger-ready, đã sanitize), `metadata.json` (31 trường), `research.json`, `quality-report.json`, `code/`, `prompts/`; `index.json`; bảng tin `output/README.md` (GitHub tự hiển thị) và dashboard HTML; Job Summary. |
| **Vận hành** | GitHub Actions 1 lần/ngày lúc 17:00 giờ Việt Nam, chạy tay có tham số, concurrency, retention 3 ngày, journal phục hồi, ghi nhận chạy trễ/bỏ lỡ lịch. |

---

## 2. Kiến trúc tổng thể

```
src/
├── core/            # Schema Pydantic (models), cấu hình (config), lỗi
├── utils/           # HTTP client lịch sự, thời gian, văn bản, khóa, IO nguyên tử, log che secrets
├── collectors/      # RSS/Atom, HN, DEV, GitHub, Reddit, Product Hunt, Trends, Sitemap, JSON-LD, HTML
├── extractors/      # trafilatura + JSON-LD/meta, giấy phép, code snippet, liên kết
├── ranking/         # Phân loại, clustering, Trend Score, chọn chủ đề
├── deduplication/   # Fingerprint, SimHash, detector nhiều lớp, embeddings tùy chọn, hiệu chỉnh ngưỡng
├── research/        # Research Engine, tìm nguồn liên quan, chống prompt injection
├── ai_providers/    # Adapter Gemini, router, cost guard (free tier), usage, JSON parse
├── editorial/       # PromptLibrary, 7 stage, economy mode, sửa bài, hậu xử lý trích dẫn
├── seo/             # Slug, meta, tiêu đề, site index (liên kết nội bộ thật)
├── validation/      # HTML, code, trích dẫn, bản quyền, văn phong, Quality Gate
├── exporters/       # Markdown, Blogger HTML, JSON, index, dashboard, Job Summary, phân tích template
├── storage/         # History index, journal & phục hồi, retention, trạng thái lần chạy
├── pipeline.py      # Điều phối các bước
└── main.py          # CLI
```

Nguyên tắc thiết kế chính:

- **Tách biệt nghiệp vụ và AI**: module nghiệp vụ chỉ gọi `ProviderRouter.generate(AIRequest)`; đổi model chỉ chạm `config/providers.yaml`.
- **URL không bao giờ do AI tạo**: AI chỉ dẫn nguồn bằng mã nội bộ `[S1]` thuộc Source Registry đã truy cập thật và liên kết nội bộ bằng mã `L1` từ site index thật; Python kiểm chứng mã rồi **gỡ mã khỏi bài** (`blogger.citation_style: end_only`) và tự dựng mục "Nguồn tham khảo" ở cuối bài. Muốn hiện số chú thích `[1]` trong bài như trước: đặt `citation_style: numeric`.
- **Tin 24 giờ qua, tham khảo không giới hạn**: chủ đề chỉ lấy từ bài xuất bản trong `run.window_hours` (24) giờ **trước thời điểm chạy** — cửa sổ trượt theo thời điểm chạy thực tế nên đổi lịch cron không cần sửa cấu hình nào khác và không bỏ sót bài đăng giữa hai lần chạy hằng ngày; nguồn chỉ ghi **ngày** (không có giờ, hoặc đóng dấu 00:00) được nhận khi ngày đó giao với cửa sổ — không đoán giờ, không lấy rộng hơn độ chính xác của ngày; tài liệu nền ở bước nghiên cứu (docs, release notes, repo…) không bị giới hạn ngày.
- **Python là trọng tài cuối**: số từ, độ dài meta, HTML, cú pháp code, số liệu có trong nguồn, trùng nguyên văn… đều đo bằng Python, không tin vào "AI tự đếm".
- **Dữ liệu ngoài là không đáng tin**: trung hòa, bọc `<untrusted_source>`, loại nguồn rủi ro cao, AI không có tool/secrets, đầu ra chỉ được parse như dữ liệu.
- **Không database server**: JSON/JSONL trong repo; `index.json` dựng lại từ đĩa nên luôn nhất quán.

---

## 3. Sơ đồ hoạt động

```mermaid
flowchart TD
    A[GitHub Actions<br/>10:00 UTC = 17:00 VN<br/>hoặc workflow_dispatch] --> B[Collect<br/>API → RSS → JSON-LD → Sitemap → HTML<br/>robots.txt · rate limit · cache]
    B --> C[Chuẩn hóa schema · chỉ bài đăng trong<br/>24 giờ trước lúc chạy<br/>phân loại danh mục]
    C --> D[Topic Clustering<br/>+ Trend Score 100 điểm]
    D --> E{Chống trùng lặp<br/>run hiện tại · 3 ngày · lịch sử · ahi.id.vn}
    E -- trùng --> X[Loại chủ đề]
    E -- mới / cập nhật --> F[Chọn ≤ 3 chủ đề + dự phòng]
    F --> G[Research Engine<br/>3–8 nguồn · Source Registry S1..Sn<br/>chống prompt injection]
    G --> H{Model Gemini khả dụng?<br/>Free tier · quota từng model}
    H -- không --> P[Lưu dossier + pending-topics<br/>không phát sinh chi phí, không nội dung giả]
    H -- có --> I[Stage 1-3: Topic Analyst · Researcher · Strategist]
    I --> J[Stage 4: Expert Writer]
    J --> K[Stage 5-6: Critical Reviewer · SEO Editor]
    K --> L{Stage 7: Quality Gate<br/>Python + AI reviewer ≥ 85<br/>+ điều kiện bắt buộc}
    L -- chưa đạt & còn lượt --> J
    L -- đạt --> M[draft]
    L -- không đạt sau 2 lần sửa --> N[needs_review / rejected]
    M --> O[Xuất article.md · article.html · metadata · research · quality<br/>journal → history index]
    N --> O
    O --> R[Retention 3 ngày · index.json · dashboard · báo cáo]
    P --> R
    X --> R
    R --> S[Commit & push (không force) · Job Summary]
```

---

## 4. Cấu trúc thư mục

```
.github/workflows/
  editorial-pipeline.yml   # pipeline chính (lịch + chạy tay)
  tests.yml                # ruff + pytest
  pages.yml                # tùy chọn công khai dashboard (mặc định tắt)
config/
  settings.yaml  sources.yaml  categories.yaml  ranking.yaml  providers.yaml  blogger.yaml
  tracks.yaml              # tuyến nội dung: tin trong ngày, Blogger, Prompt AI, lập trình, góc nhìn aHí
prompts/
  editorial-persona.md  shared-rules.md  topic-analyst.md  researcher.md  editorial-strategist.md
  expert-writer.md  critical-reviewer.md  seo-editor.md  quality-reviewer.md
editorial-samples/         # bài mẫu văn phong do chủ website cung cấp
src/                       # mã nguồn (mục 2)
data/
  history/                 # chỉ mục dài hạn (topics.jsonl, site-index.json) — KHÔNG bị retention xóa
  cache/                   # cache HTTP (không commit)
  state/                   # quota AI, lịch chạy, sức khỏe nguồn, journal, baseline sitemap
output/
  articles/YYYY-MM-DD/seo-slug/   # bài viết (giữ 3 ngày)
  research/YYYY-MM-DD/…/          # dossier của chủ đề không viết bài
  reports/YYYY-MM-DD/             # báo cáo từng lần chạy
  index.json  dashboard.html  README.md (bảng tin — GitHub tự hiển thị)
tests/                     # unit + integration (chỉ trong bản phát triển, không có trong gói GitHub)
requirements.txt  requirements-optional.txt
.gitignore  LICENSE  HUONG-DAN-CAI-DAT.md
```

---

## 5. Tạo GitHub repository

> Hướng dẫn từng bước chi tiết (kể cả cách tải lên không cần dòng lệnh, cấu hình quyền, chạy thử và xử lý sự cố): xem **[HUONG-DAN-CAI-DAT.md](HUONG-DAN-CAI-DAT.md)**.

1. Tạo repository mới trên GitHub, **khuyến nghị Private** — nếu repository Public, các bản nháp trong `output/` sẽ công khai ngay khi được commit.
2. Đưa mã nguồn lên:
   ```bash
   git init
   git add .
   git commit -m "aHí Editorial Intelligence"
   git branch -M main
   git remote add origin https://github.com/<tài-khoản>/<repo>.git
   git push -u origin main
   ```
3. Vào **Settings → Actions → General → Workflow permissions**: chọn *Read and write permissions* (workflow cần commit kết quả; quyền vẫn được giới hạn trong từng job).
4. Thêm Secrets/Variables theo mục 7, rồi chạy thử workflow *Editorial Pipeline* bằng **Run workflow** với `dry_run = true`.

---

## 6. Thiết lập AI API keys & Free Tier

Hệ thống **chỉ dùng Google Gemini API ở free tier** — không có provider trả phí hay dịch vụ AI nào khác (Groq, OpenRouter, GitHub Models, Hugging Face, Ollama, OpenAI, Claude đã bị gỡ khỏi mã nguồn). Schema cấu hình chỉ chấp nhận `protocol: gemini` và `cost_model: free_tier`.

1. Vào [Google AI Studio](https://aistudio.google.com/apikey) → **Create API key**, tạo key trong một Google Cloud project **không bật billing** (nếu bật billing, request vượt free tier sẽ bị tính phí).
2. Lưu key vào secret `GEMINI_API_KEY`.

Router dùng các model theo đúng thứ tự trong `config/providers.yaml → model_preferences`; model hết hạn mức ngày (theo `model_limits` hoặc Google trả 429) hay quá tải (503) → tự chuyển model kế tiếp:

| Thứ tự | Model | Free tier (RPM · TPM · RPD) |
|---|---|---|
| 1 | `gemini-helium` | 5 · 250K · 20 |
| 2 | `gemini-4-hydrogen` | 5 · 250K · 20 |
| 3 | `gemini-3.8-flash` | 5 · 250K · 20 |
| 4 | `gemini-3.6-flash` | 5 · 250K · 20 |
| 5 | `gemini-3-flash-preview` | 5 · 250K · 20 |
| 6 | `gemini-3.5-flash-lite` | 15 · 250K · 500 |
| 7 | `gemini-3.1-flash-lite` | 15 · 250K · 500 |

Tổng ~100 request/ngày trên 5 model mạnh + 1.000 request/ngày trên 2 model Flash-Lite (RPD reset lúc 0h giờ Thái Bình Dương = 14h/15h giờ Việt Nam). Router giãn request theo RPM/TPM **của từng model** (TPM chỉ tính token đầu vào như Google), tự chờ rồi thử lại khi gặp 429 ngắn; model quá tải (503 "high demand"/timeout) được **tạm tránh** (`routing.overload_cooldown_seconds`, mặc định 10 phút) rồi dùng model dự phòng; khi mọi model đều đang bị tạm tránh, router thử lại model hết hạn tạm tránh sớm nhất; câu trả lời bị cắt cụt được thử lại một lần với hạn mức token gấp đôi. Không gửi `temperature` cho Gemini 3+ và `gemini-helium` (Google đã ngừng hỗ trợ); có tùy chọn `thinking_level`. Hạn mức do Google quyết định và có thể đổi — đối chiếu [bảng hạn mức chính thức](https://ai.google.dev/gemini-api/docs/rate-limits) rồi sửa `model_limits` nếu cần (log ghi hạn mức thật khi Google trả 429).

**Ghim model**: variable `GEMINI_MODEL` (hoặc tham số *Gemini model* khi chạy tay) — model đó hết hạn mức thì vẫn tự chuyển sang model kế tiếp trong danh sách. Model **không** có trong `model_preferences` thì không bao giờ được gọi.

**Không nhầm lẫn tài khoản chatbot với API**: gói Gemini trong ứng dụng/Google One **không** bao gồm API. Hệ thống chỉ dùng API chính thức — không dùng unofficial API, cookie phiên hay tự động hóa trình duyệt.

Kiểm tra trạng thái (không in giá trị secret):

```bash
python -m src.main providers check               # cấu hình, model được chọn, hạn mức và số request đã dùng hôm nay
python -m src.main providers check --list-models # liệt kê model của API key (gọi API danh sách model, miễn phí)
python -m src.main providers check --ping        # gửi 1 request rất nhỏ để xác minh key (tốn 1 request quota)
```

---

## 7. Cấu hình GitHub Secrets & Variables

**Settings → Secrets and variables → Actions**.

**Secrets** (giá trị bí mật):

| Secret | Dùng cho |
|---|---|
| `GEMINI_API_KEY` | **Bắt buộc** — Gemini API (free tier) |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | (tùy chọn) Nguồn Reddit (OAuth app-only) |
| `PRODUCTHUNT_TOKEN` | (tùy chọn) Product Hunt API v2 (số vote) |
| `BRAVE_SEARCH_API_KEY`, `SEARXNG_BASE_URL` | (tùy chọn) Web search cho Research Engine |

**Variables** (không bí mật, đều tùy chọn): `MAX_ARTICLES_PER_RUN` (mặc định 6), `MAX_RETRIES` (3), `GEMINI_MODEL` (để trống = theo thứ tự ở trên), `ENABLE_PAGES`.

Mỗi secret chỉ được cấp cho bước workflow cần đến nó; log tự che giá trị secret (GitHub masking + bộ lọc redaction nội bộ).

---

## 8. Chạy local

Yêu cầu Python 3.11+ (khuyến nghị 3.12; đã kiểm thử 3.13).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
# tạo tệp .env chứa dòng: GEMINI_API_KEY=<key của bạn>   (không commit .env)

python -m src.main config check                # kiểm tra toàn bộ cấu hình + prompt
python -m src.main sources check               # kiểm tra thực tế từng nguồn (status, items, robots.txt)
python -m src.main run --dry-run               # thu thập + xếp hạng + nghiên cứu, không gọi AI, không ghi output
python -m src.main run --research-only         # nghiên cứu & lưu dossier, không viết bài
python -m src.main run                         # pipeline đầy đủ
```

Tham số của `run`: `--category ai-news`, `--track blogger-template` (chỉ viết cho một tuyến nội dung — mọi suất của lần chạy dành cho tuyến đó), `--date 2026-11-30` (chỉ trong thời hạn lưu trữ 3 ngày, không ở tương lai), Tham số của `run`: `--category ai-news`, `--track blogger-template` (chỉ viết cho một tuyến nội dung — mọi suất của lần chạy dành cho tuyến đó), `--date 2026-11-30` (chỉ trong thời hạn lưu trữ 3 ngày, không ở tương lai), `--max-articles 2`, `--stage-mode full|economy|auto`. Ghim model Gemini: đặt `GEMINI_MODEL=gemini-3.8-flash` trong `.env`.

Lệnh tiện ích:

| Lệnh | Mục đích |
|---|---|
| `python -m src.main tracks` | Xem các tuyến nội dung, số bài đã viết hôm nay và số suất của lần chạy kế tiếp |
| `python -m src.main retention --dry-run` | Xem trước các mục sẽ bị xóa |
| `python -m src.main index` | Dựng lại `output/index.json` và dashboard |
| `python -m src.main validate output/articles/<ngày>/<slug>` | Kiểm tra lại bài sau khi bạn chỉnh tay |
| `python -m src.main site-index refresh` | Làm mới danh sách bài thật trên ahi.id.vn |
| `python -m src.main blogger analyze-template <template.xml hoặc URL>` | Phân tích class CSS thật của template |
| `python -m src.main dedup calibrate` | Precision/recall của ngưỡng chống trùng lặp |
| `python -m src.main samples import --max-posts 3` | Nhập bài của chính bạn làm mẫu văn phong |
| `python -m src.main recover` | Phục hồi giao dịch ghi bài dang dở |

---

## 9. Chạy GitHub Actions

Workflow `Editorial Pipeline` chạy **1 lần/ngày** theo cron `0 10 * * *` (17:00 giờ Việt Nam). **Đổi giờ chạy chỉ cần sửa `cron`**: cửa sổ dữ liệu tính theo thời điểm chạy, còn bộ ghi nhận chạy trễ/bỏ lỡ lịch đọc trực tiếp biểu thức cron đã kích hoạt lần chạy. Chạy tay: **Actions → Editorial Pipeline → Run workflow** với các tham số *Category, Track, Target date, Maximum articles, Gemini model, Dry-run, Research-only* (*Track* = `auto` chia suất theo `config/tracks.yaml`; chọn một tuyến để chỉ viết cho tuyến đó; *Gemini model* = `auto` dùng thứ tự ở mục 6).

Các bước: (1) checkout → (2) Python → (3) cài & cache dependencies → (4) load cấu hình & kiểm tra secrets → (5-6) thu thập, chuẩn hóa, phân loại → (6-7) chống trùng lặp & xếp hạng → (8) nghiên cứu ≤ 3 chủ đề → (9-11) tạo, kiểm duyệt, xuất bài & cập nhật chỉ mục lịch sử → (12) xóa nội dung hết hạn → (13) cập nhật `index.json`, dashboard, báo cáo → (14) commit & push → (15) Job Summary. Các bước 12, 13, 15 **luôn chạy**, kể cả khi bước trước lỗi.

An toàn vận hành:

- `concurrency` đảm bảo không có hai lần chạy cùng ghi dữ liệu (lần sau chờ lần trước); local dùng khóa tệp `data/state/pipeline.lock`.
- **Idempotent**: chạy lại không tạo bài trùng (history index + kiểm tra trùng nhiều lớp + ID bài xác định; bài viết sau trong cùng lần chạy cũng được so với bài vừa viết); giao dịch ghi bài có journal và tự phục hồi. Workflow luôn checkout **đầu nhánh mới nhất** (kể cả khi "Re-run" hay chạy tay xếp hàng sau lần chạy theo lịch), nên không làm việc trên bản dữ liệu cũ; lần chạy lại (`run_attempt` > 1) không bị tính là "chạy trễ".
- Quyền tối thiểu: workflow-level `permissions: {}`, job chỉ có `contents: write`; mọi action được pin theo commit SHA.
- **Không force-push**, không rewrite lịch sử: nếu nhánh có commit mới trong lúc chạy, kết quả được `pull --rebase` lên đầu nhánh; xung đột ở dữ liệu do pipeline sinh ra được tự giải (giữ bản của lần chạy, `data/history/*.jsonl` gộp dòng nhờ `merge=union`, `index.json`/dashboard được dựng lại từ cây đã gộp). Chỉ báo lỗi khi sau 3 lần vẫn không push được.
- GitHub Actions có thể khởi chạy **trễ hoặc bỏ lỡ lịch** khi tải cao; pipeline ghi độ trễ và các lịch bị bỏ lỡ vào báo cáo/Job Summary (`data/state/schedule.json`).
- **Timeout có kiểm soát**: job 150 phút, bước thu thập 25 phút, nghiên cứu 30 phút, bước viết 115 phút. Bước viết không nhận chủ đề mới sau `run.generate_budget_minutes` (90 phút — đủ cho chủ đề cuối kể cả 2 lần sửa) **hoặc** khi cả lần chạy (tính từ lúc thu thập) đã quá `run.total_budget_minutes` (120 phút), để các bước dọn dẹp/commit luôn kịp chạy trong 150 phút của job. Chủ đề còn lại được liệt kê trong `pending-topics.json` (chỉ để theo dõi — chúng chưa vào lịch sử nên lần chạy sau được xếp hạng lại như chủ đề mới nếu còn trong cửa sổ 24 giờ). Tiến độ được lưu sau mỗi chủ đề.
- Repository **public** không có hoạt động trong 60 ngày sẽ bị GitHub tự tắt lịch chạy — bật lại ở tab Actions nếu thấy thông báo.

### Thời gian một lần chạy (đo ngày 30/11/2026)

Đo thật với 44 nguồn thật, cache trống (giống lần chạy hằng ngày). Phần AI chưa đo trực tiếp được vì máy phát triển không có API key: số request và kích thước token được đo trên 3 chủ đề và hồ sơ nghiên cứu thật, thời gian được mô phỏng với 3 mức tốc độ sinh token giả định (lúc đo dùng hạn mức cũ 200 RPM; với hạn mức hiện tại 5 request/phút mỗi model, router phải giãn request nên phần AI có thể lâu hơn vài phút).

| Phần | Thời gian | Ghi chú |
|---|---:|---|
| Khởi động job (checkout, Python, cài thư viện, cache) | ~0,5–1,5 phút | `pip install` không có cache: 68 giây; các lần sau dùng cache pip nhanh hơn |
| Kiểm tra cấu hình & provider | ~2 giây | |
| Thu thập 44 nguồn (tuần tự) | ~2–3 phút | ~3–4 giây/nguồn khi cache trống; một nguồn mạng chập chờn có thể thêm ~50 giây |
| Xếp hạng + chống trùng lặp + nghiên cứu 3 chủ đề | ~15 giây | +~20 giây cho mỗi chủ đề dự phòng phải nghiên cứu thêm |
| Phần AI — 3 bài, 21 request (~154 nghìn token) | 4–20 phút | nhanh 200 token/s · trung bình 100 token/s (+30% token suy nghĩ) · chậm 50 token/s (+60%) |
| Phần AI — trường hợp xấu: mỗi bài sửa 2 lần (39 request) | 9–42 phút | ở tốc độ nhanh, giới hạn 50.000 TPM buộc chờ thêm ~2 phút |
| Kiểm duyệt bằng Python, xuất tệp, retention, index, dashboard, commit | < 30 giây | ~1–2 giây/bài |
| **Tổng một lần chạy (3 bài)** | **~8–25 phút thường gặp, tối đa ~50 phút** | |
| **Tổng một lần chạy (6 bài — mặc định từ 01/2027)** | **~25–50 phút thường gặp, tối đa ~120 phút** | thu thập 74 nguồn đo 01/01/2027: ~1 phút (cache trống: vài phút); 1 lần/ngày ≈ 750–3.000 phút/tháng — **có thể vượt 2.000 phút của repository Private gói Free**: dùng repository Public hoặc đặt `MAX_ARTICLES_PER_RUN` = 3–4 |

Số đo thật của từng lần chạy nằm trong Job Summary (mục **Thời gian**: từng pha, thời gian xử lý mỗi chủ đề, tổng thời gian chờ AI của từng provider) và tổng thời gian job trên trang Actions.

---

## 10. Thêm / chỉnh nguồn dữ liệu

Mỗi nguồn khai báo trong `config/sources.yaml`:

```yaml
- id: smashing-magazine            # chữ thường, gạch ngang
  name: Smashing Magazine
  domain: smashingmagazine.com
  url: https://www.smashingmagazine.com/feed/
  homepage: https://www.smashingmagazine.com/
  method: rss                      # api | rss | jsonld | sitemap | html
  collector: rss                   # rss, hn_algolia, devto, github_search, reddit, producthunt_api,
                                   # google_trends, sitemap, jsonld_listing, html_listing
  categories: [web-design]         # id trong categories.yaml
  language: en
  trust_score: 0.88                # 0-1
  priority: 7                      # 1-10
  rate_limit: { requests_per_minute: 20 }
  enabled: true
  fetch_full_text: true            # cho phép tải trang để trích xuất (vẫn tuân thủ robots.txt)
  license: "…"                     # giấy phép/chính sách nếu xác định được
  options: { max_items: 30, default_timezone: "Asia/Ho_Chi_Minh" }
```

Quy trình: thêm nguồn với `enabled: false` → `python -m src.main sources check --id <id> --all` → nếu hoạt động và robots.txt cho phép thì bật. Không giả mạo User-Agent để vượt chặn: ngày kiểm tra (30/11/2026) VnExpress trả 404 cho bot, VentureBeat trả 429, Search Engine Land trả 403 nên đang tắt kèm ghi chú. Nguồn lỗi liên tiếp 3 lần sẽ tạm ngưng 12 giờ (circuit breaker, `data/state/source-health.json`). Mất mạng (≥ 60% nguồn lỗi kết nối) được báo là **lỗi mạng** và làm lần chạy thất bại (không bị nhầm thành "robots.txt chặn" hay "không có chủ đề"). Repo GitHub: README và giấy phép lấy qua GitHub API; repo spam (nhiều tài khoản mới đăng cùng lúc, sao tăng bất thường, README mồi tải tệp) bị loại. Trang được tải với `Accept-Language: en,vi;q=0.8` để nhận bản gốc thay vì bản dịch máy.

**Nguồn bổ sung 01/2027** (30 nguồn, đã kiểm tra thực tế feed hoạt động và có bài mới; tổng 80 nguồn, 74 bật): *Prompt AI & tự động hóa* — Simon Willison, One Useful Thing, Latent Space, n8n, Zapier, AWS ML Blog, Replicate, KDnuggets, Social Media Today, HubSpot Marketing; *Blogger & web* — Fineshop Design, Search Engine Roundtable, Frontend Masters, WebKit, Ahmad Shadeed, Josh W. Comeau; *Lập trình* — Real Python, InfoQ, Martin Fowler, The Pragmatic Engineer, Cloudflare, Vercel, TypeScript, Go, Rust, VS Code, JetBrains, Viblo (tiếng Việt); *Góc nhìn* — Stratechery, IEEE Spectrum AI. Nguồn trả phí (Stratechery, The Pragmatic Engineer) để `paywall: true`, `fetch_full_text: false` — chỉ dùng phần công khai. Đã thử nhưng không đạt kiểm tra (feed lỗi/không có), nên không thêm mới: LangChain, OpenAI Developers, TikTok Newsroom, Stack Overflow, VnExpress (feed khác), Anthropic Engineering, The Batch, Mistral, Runway, Google Cloud AI, Make.

Danh mục, từ khóa (Anh–Việt, **phân biệt dấu** — hãy viết từ khóa tiếng Việt có dấu đầy đủ để "seo" không khớp nhầm "sẹo", "go" không khớp "gỡ") và trọng số: `config/categories.yaml`. Trọng số Trend Score và ngưỡng chọn chủ đề: `config/ranking.yaml`.

### Tuyến nội dung (`config/tracks.yaml`)

Mỗi lần chạy viết **tối đa 6 bài** (`MAX_ARTICLES_CAP` trong `src/core/config.py`), chia theo tuyến:

| Tuyến (`id`) | Nội dung | Cửa sổ nguồn | Loại bài | Nhãn Blogger |
|---|---|---|---|---|
| `daily-news` — Tin mới trong ngày | Tin nóng, AI, lập trình, lỗi, sự cố… như trước | 24 giờ | mọi loại | theo danh mục |
| `blogger-template` — Thủ thuật Blogger template | Nâng cấp giao diện, tính năng template (XML, b:skin, CSS/JS, widget) | 7 ngày | hướng dẫn | Website và Blogger |
| `ai-prompt-automation` — Prompt AI & Tự động hóa | Prompt tạo sản phẩm, công cụ tự động hóa, flow, ứng dụng AI | 7 ngày | hướng dẫn prompt, hướng dẫn | AI và Prompt |
| `programming-tech` — Kỹ thuật & Kiến thức lập trình | Kỹ thuật, kiến thức, công nghệ/ứng dụng mới | 7 ngày | hướng dẫn, giải thích, phân tích | Lập trình |
| `ahi-perspective` — Góc nhìn aHí | Nhận định, quan điểm của aHí về chủ đề đang được bàn luận | 72 giờ, ≥ 2 nhà xuất bản độc lập | quan điểm | Góc nhìn của aHí |

- **Chia suất**: `allocation.reserved` giữ 2 suất cho *Tin mới trong ngày*; 4 suất còn lại chia cho 4 tuyến chuyên đề (mỗi tuyến `max_per_run: 1`). Khi giảm `max_articles`, tuyến có **ít bài nhất hôm nay** được ưu tiên, hòa thì tuyến có **ít bài nhất trong các ngày trước còn lưu** (3 ngày retention), rồi theo thứ tự trong tệp. Mỗi tuyến bị giới hạn bởi `max_per_run` và `max_per_day` (tuyến chuyên đề 2 bài/ngày để nhận suất nhường). Chạy riêng một tuyến (`--track`) có thể dùng cả 6 suất cho tuyến đó (bỏ giới hạn `max_per_category`). Xem kế hoạch: `python -m src.main tracks`.
- **Không hạ chuẩn để lấp suất**: mỗi tuyến dùng ngưỡng Trend Score riêng (`min_trend_score`, cao hơn cho *Góc nhìn aHí*) và qua đủ các lớp chống trùng/veto như cũ. Tuyến không có chủ đề đạt chuẩn thì bỏ trống; với `allocation.fallback: true`, suất đó được nhường cho chủ đề dự phòng của tuyến khác (vẫn trong hạn mức ngày). Một tin không bao giờ được chọn cho hai tuyến.
- **Chuẩn biên tập theo tuyến**: `brief` (định hướng) và `checklist` (tiêu chí bắt buộc) được đưa vào cả 7 giai đoạn; Critical Reviewer coi tiêu chí không đạt là lỗi `major`, Quality Reviewer ghi vào `must_fix` và hạ điểm. Loại bài được giữ trong tuyến (ví dụ bài Blogger luôn là `tutorial`, nên Quality Gate bắt buộc có code hoàn chỉnh). Các tuyến kiến thức định nghĩa lại "mới": nguồn trong 7 ngày, nội dung còn đúng, chưa được aHí viết, không phải kiến thức nhập môn đại trà.
- **Mọi tiêu chuẩn chung giữ nguyên**: Quality Score ≥ 85, 1800–3000 từ, meta description 140–149 ký tự, chỉ dữ kiện đã kiểm chứng, trạng thái chỉ `draft`/`needs_review`.
- **Bài hướng dẫn prompt phải dùng được để làm ra sản phẩm** (ví dụ chuỗi prompt tạo video ngắn quảng cáo sản phẩm trên TikTok: phân tích sản phẩm → hook + kịch bản có mốc giây → danh sách cảnh → prompt công cụ tạo video → lời thoại/phụ đề/CTA → checklist trước khi đăng). Python đo trong mỗi khối ```` ```prompt ```` ≥ 25 từ 5 thành phần: vai trò, nhiệm vụ, biến đầu vào `{…}`, ràng buộc, định dạng đầu ra. Bài `prompt_guide` không có prompt nào đủ ≥ 4/5 thành phần → **trượt bắt buộc** (`prompt_structure`); prompt còn thiếu thành phần (`prompt_structure_complete`) hoặc nhiều prompt rời rạc không nhận kết quả bước trước (`prompt_chain`) → trừ điểm và có hướng dẫn sửa cụ thể. Ví dụ đầu ra phải ghi là minh họa; thông số nền tảng/công cụ chỉ lấy từ nguồn.
- **Lọc chủ đề không phù hợp**: ngoài listicle/quảng cáo/PR, nay loại thêm nội dung người lớn/NSFW hoặc lạm dụng dịch vụ (`unsafe`), repo GitHub làm phễu dẫn khách sang trang ngoài (`promo`) và bản tin tổng hợp nhiều chuyện như "Video Recap", "This Week in…" (`roundup`).
- Bài ghi `track`/`track_name` trong `metadata.json`, `index.json`, dashboard (bộ lọc *Tuyến nội dung*) và Job Summary (bảng chia suất). Bài cũ chưa có `track` được tính là *Tin mới trong ngày*.
- Thêm/sửa tuyến: chỉnh `config/tracks.yaml` (chú thích đầu tệp mô tả từng trường), chạy `python -m src.main config check`; nếu đổi `id`, cập nhật danh sách `track` trong `.github/workflows/editorial-pipeline.yml`. Tắt toàn bộ (quay về chế độ chỉ tin trong ngày): `enabled: false` hoặc biến môi trường `AHI_TRACKS=false`.

---

## 11. Chỉnh sửa phong cách aHí

- **Hồ sơ biên tập cố định**: `prompts/editorial-persona.md` (danh tính, văn phong, quy tắc đại từ "mình"/"aHí", trung thực biên tập — không bịa trải nghiệm).
- **Prompt từng stage**: `prompts/*.md` (front matter: giới hạn token, nhiệt độ; phần `<!-- system -->` và `<!-- user -->` dùng Jinja2 sandbox). Chạy `python -m src.main config check` sau khi sửa.
- **Bài mẫu**: đặt bài của bạn vào `editorial-samples/*.md` (hoặc `python -m src.main samples import`). Bài mẫu chỉ dùng để học văn phong, giới hạn bởi `editorial.samples_max_chars`.
- **Ghi nhận vai trò AI**: `editorial.ai_disclosure` trong `config/settings.yaml` (bật/tắt, nội dung).

---

## 12. Dashboard

Có hai dạng, cùng dữ liệu (`output/index.json`), được cập nhật sau mỗi lần chạy:

**Bảng tin trên GitHub — `output/README.md`** (cách nhanh nhất): mở thư mục `output/` trong repository trên web, GitHub tự hiển thị trang này — dùng được cả với repository **Private** (không cần GitHub Pages). Gồm: tổng quan (số bài, đạt chuẩn/cần biên tập/bị loại, Quality trung bình), lần chạy gần nhất (thời lượng, cửa sổ 24 giờ, AI đã dùng), bảng bài viết theo ngày với liên kết tới `article.md`/HTML/metadata/báo cáo chất lượng/nghiên cứu, khối "thông tin đăng Blogger" của từng bài (slug, mô tả tìm kiếm, nhãn, từ khóa, gợi ý ảnh, nguồn, lý do chưa đạt), chủ đề chỉ nghiên cứu và lịch sử chạy.

**Dashboard tương tác — `output/dashboard.html`** — trang tĩnh, không cần backend:

- Mở trực tiếp bằng trình duyệt (dùng dữ liệu nhúng — trên GitHub: mở tệp → *Download raw file*), hoặc chạy `python -m http.server -d output 8000` rồi mở `http://localhost:8000/dashboard.html` (đọc `index.json` mới nhất).
- KPI: bài viết trong 3 ngày, bài mới nhất, lần chạy gần nhất, số chủ đề đã nghiên cứu, số bài bị loại, model Gemini đã dùng, Quality Score trung bình.
- Bảng bài viết với Trend Score và Quality Score (vạch ngưỡng 85), bộ lọc ngày/danh mục/trạng thái, tìm kiếm.
- Chi tiết bài: xem trước HTML trong `iframe sandbox` (không chạy script), sao chép tiêu đề/slug/meta/HTML Blogger, tải Markdown/HTML/JSON, danh sách nguồn, báo cáo chất lượng.
- Dark mode (theo hệ điều hành hoặc nút chuyển), responsive, không tải tài nguyên ngoài, không chứa API key.
- **GitHub Pages (tùy chọn, mặc định tắt)**: đặt variable `ENABLE_PAGES=true`, chạy workflow *Publish Dashboard* và gõ `PUBLISH`. Cân nhắc kỹ vì dashboard công khai các bản nháp chưa duyệt.

---

## 13. Dùng nội dung trong Blogger

1. Mở dashboard → chọn bài **Đạt chuẩn — bản nháp** → đọc kỹ tab *Báo cáo chất lượng* và *Nguồn tham khảo*.
2. Blogger → *Bài đăng mới* → nhập tiêu đề (nút "Sao chép" tiêu đề).
3. Chuyển trình soạn thảo sang **chế độ HTML** → dán "HTML cho Blogger" (đã bỏ H1 vì Blogger tự hiển thị tiêu đề).
4. *Cài đặt bài đăng*: liên kết cố định tùy chỉnh = slug; mô tả tìm kiếm = meta description; nhãn = tags.
5. Tạo ảnh đại diện từ `featured_image_prompt`, đặt alt = `featured_image_alt`.
6. Kiểm duyệt dữ kiện, số liệu, trích dẫn, nhận định và code; chỉnh sửa theo giọng của bạn rồi mới xuất bản.

HTML dùng đúng class của template ahi.id.vn (đã phân tích từ trang thật): `<pre class="python|js|css|html|sql…"><code>`, `<pre class="prompt">`, `<pre class="text">`, `<div class="callout note|tip|warn|danger">`; bảng được template tự bọc `.table-wrap`; khối "Có thể bạn quan tâm" do template tự chèn nên bài không chèn thêm. Đổi template? Chạy `python -m src.main blogger analyze-template <tệp template.xml>` và cập nhật `config/blogger.yaml` — hệ thống không dùng class chưa xác minh.

Hệ thống **không tự đăng bài** lên Blogger.

---

## 14. Quality Gate & quy tắc biên tập

**Thang 100 điểm (chỉ số nội bộ, không phải điểm của Google):** Originality & Added Value 20 · Factual Accuracy 20 · Research Quality 15 · Expert Analysis 15 · Practical Usefulness 10 · Writing Quality 10 · SEO Quality 10. AI reviewer chấm tiêu chí định tính; Python tính SEO và áp **trần điểm** khách quan (số liệu không có trong nguồn, trùng nguyên văn, số nguồn xác minh, bullet/đoạn một câu/sáo ngữ, bịa trải nghiệm).

**Đạt (`draft`)** khi ≥ 85 điểm **và** đạt mọi điều kiện bắt buộc: metadata hợp lệ · meta 140–149 ký tự · 1.800–3.000 từ · không trùng lặp · dữ kiện quan trọng có nguồn · không trích dẫn/URL bịa · code an toàn và đúng cú pháp · không vi phạm bản quyền · **nội dung độc lập (không phải bản viết lại/dịch lại một bài nguồn)** · **không còn lỗi nghiêm trọng mà Critical Reviewer nêu ở bản nháp hiện tại** · **bài đăng không còn mã nguồn nội bộ `[S#]`** · HTML hợp lệ, an toàn · không bịa trải nghiệm · ≥ 2 nguồn xác minh **có toàn văn** (tóm tắt RSS/trang bị chặn chỉ là siêu dữ liệu, vẫn được trích dẫn nhưng không được tính). Chưa đạt → AI sửa tối đa **2 lần** trong phạm vi quota; mỗi bản nháp mới đều được Critical Reviewer phản biện lại; hệ thống xuất **bản tốt nhất** (ít lỗi bắt buộc nhất, điểm cao nhất) chứ không phải bản cuối; lỗi AI giữa chừng không làm mất bản nháp đã viết → `needs_review` hoặc `rejected` kèm lý do và danh sách kiểm tra thủ công. Không dùng "điểm phát hiện AI".

**Chống "viết lại tin"** (`src/validation/originality.py` + Critical/Quality Reviewer): tỷ lệ **câu** phân tích (câu không mang mã dữ kiện) ≥ `editorial.min_analysis_ratio` (0,35); một nguồn không chiếm quá `editorial.max_source_dominance` (60%) số trích dẫn (nguồn chính thức/gốc được miễn ở cảnh báo cân bằng nguồn); mở bài không theo kiểu "Vừa qua, X đã công bố…". Vi phạm → giới hạn điểm Originality/Expert Analysis và yêu cầu sửa cụ thể; AI reviewer kết luận `is_rewrite_of_source` hoặc `paraphrase_risk: high` → bắt buộc viết lại theo bản đồ lập luận. Topic Analyst chấm `analysis_potential` < 5 (thiếu chất liệu cho lập luận độc lập) → Python loại chủ đề.

**Kiểm soát chất lượng biên tập đo bằng Python** (không phụ thuộc điểm AI — AI reviewer chấm dễ dãi vẫn không đưa được bài dở thành `draft`):

| Kiểm tra (bắt buộc) | Chặn điều gì |
|---|---|
| `independent_content` | bài dịch/viết lại một nguồn: Critical Reviewer báo `paraphrase_risk: high`, Quality Reviewer báo `is_rewrite_of_source`, hoặc Python thấy bài đi theo đúng trình tự tên riêng/số liệu của một nguồn (bắt được cả bản dịch Anh → Việt) |
| `no_ai_boilerplate` · `editorial_minimum` | văn phong AI rập khuôn: mở bài "Trong thời đại…", kết bài tóm tắt lại, sáo ngữ ("thay đổi cuộc chơi", "đóng vai trò quan trọng"), câu mở đầu lặp, rào đón, tiêu đề mục chung chung, mục không có chi tiết cụ thể, không có chính kiến |
| `no_padding_repetition` · `prose_structure` | độn chữ bằng câu/đoạn lặp (trừ khỏi số từ hiệu dụng); bài chỉ toàn gạch đầu dòng |
| `facts_sourced` | số liệu phải khớp **cả đơn vị** với nguồn ("72%" không được "72 giờ" chống lưng); trích dẫn lời nói/"khảo sát của X" phải truy được về câu trong nguồn |
| `topic_relevance` | bài lạc đề so với hồ sơ nghiên cứu và cụm chủ đề |
| `technical_examples` · `promised_examples_present` | bài hướng dẫn/prompt/lập trình không có ví dụ code/prompt; mã `[[CODE:Cn]]` bị từ chối; code chép từ nguồn không cho phép |
| `no_internal_codes_published` | mã nội bộ còn sót (`[S1, S2]`, `[s3]`, `[Nguồn: S3]`, `[[…]]`, `{{…}}`) và HTML nguy hiểm trong bài đăng |
| `critical_issues_resolved` · `ai_reviews_completed` | lỗi nghiêm trọng Critical Reviewer nêu chưa sửa; thiếu đánh giá AI (lỗi/hết quota) → `needs_review`, không bao giờ `rejected` |

Điểm AI ở mức cao (≥ 90% tiêu chí) phải kèm **trích dẫn bằng chứng có thật trong bài**; nhãn mơ hồ của reviewer ("cần sửa", "cao") được hiểu theo hướng chặt; điểm vượt thang bị từ chối thay vì bị cắt.

**Quy tắc đếm từ** (`src/utils/text.py`): chuẩn hóa NFC; bỏ front matter, H1 tiêu đề, khối code, HTML, URL (giữ anchor text), mã trích dẫn, mục "Nguồn tham khảo" và đoạn ghi nhận AI; tách theo khoảng trắng; mỗi token có chữ hoặc số là một từ (mỗi âm tiết tiếng Việt tính một từ).

**Code**: chỉ kiểm tra tĩnh (Python `ast`, `json`, `yaml`, parser XML/HTML, cân bằng ngoặc) và quét lệnh nguy hiểm. Code **không bao giờ được thực thi** — mỗi khối có nhãn trung thực "Mã minh họa — đã kiểm tra cú pháp tự động, chưa chạy thử". Mẫu chèn nguyên văn từ nguồn (`[[CODE:Cn]]`) có dòng ghi nguồn + giấy phép ngay dưới khối code và được liệt kê trong `code/NGUON-VA-GIAY-PHEP.md`; `research.json → code_samples` lưu toàn bộ danh mục mẫu (mẫu không được phép tái sử dụng chỉ lưu đoạn đầu ngắn + mã băm).

---

## 15. Kiểm tra quota, log và lỗi

| Nơi xem | Nội dung |
|---|---|
| Job Summary của workflow | Nguồn lỗi, chủ đề được chọn & kết quả, bài viết (điểm, số từ, độ dài meta), Gemini (request, token theo từng model), retention, cảnh báo chạy trễ |
| `output/reports/<ngày>/run-*.json` · `.md` | Báo cáo đầy đủ từng lần chạy (giữ 3 ngày) |
| `data/state/ai-usage.json` | Request/token/latency/chi phí ước tính theo ngày & provider; provider đang "hết quota tới …" |
| `data/state/source-health.json` | Lỗi liên tiếp, circuit breaker của từng nguồn |
| `data/state/schedule.json` | Độ trễ so với lịch, lịch bị bỏ lỡ |
| `data/state/pending-topics.json` | Danh sách theo dõi: chủ đề đã chọn nhưng chưa viết do hết AI quota hoặc hết ngân sách thời gian (không tự động viết tiếp — lần chạy sau xếp hạng lại từ đầu) |
| `quality-report.json` của từng bài | Điểm từng tiêu chí, kiểm tra đạt/không đạt, việc cần kiểm tra thủ công |

Log mức chi tiết: `LOG_LEVEL=DEBUG python -m src.main run …`. Trên Actions, cảnh báo/lỗi hiển thị thành annotation.

---

## 16. Lưu trữ & chống trùng lặp

- Bài viết: `output/articles/YYYY-MM-DD/seo-slug/` — chỉ giữ **hôm nay và 2 ngày trước** (Asia/Ho_Chi_Minh). Ví dụ ngày 30/11 giữ 28/11, 29/11, 30/11. Retention cũng xóa dossier, báo cáo, cache và tệp tạm hết hạn; luôn chạy kể cả khi tạo bài lỗi; chỉ xóa trong thư mục được quản lý, bỏ qua symlink, hỗ trợ `--dry-run`.
- `data/history/topics.jsonl` **không bao giờ bị xóa**: chỉ lưu Article ID, tiêu đề chuẩn hóa, slug, canonical URL nguồn, topic signature, event fingerprint, content fingerprint (SimHash), SHA-256, ngày tạo, danh mục, trạng thái — **không** lưu nội dung bài. Nhờ đó hệ thống không viết lại chủ đề cũ sau khi bài bị xóa.
- **Lưu ý Git**: xóa tệp khỏi nhánh hiện tại **không** xóa chúng khỏi lịch sử Git — mọi bản nháp từng được commit vẫn truy xuất được qua lịch sử commit. Nếu cần xóa vĩnh viễn, phải tự rewrite lịch sử (ví dụ `git filter-repo`) và force-push — hệ thống **không bao giờ tự làm việc này**. Vì vậy hãy dùng repository Private.
- Ngưỡng trùng lặp cấu hình trong `settings.yaml > deduplication`, đã hiệu chỉnh trên `tests/fixtures/dedup_pairs.jsonl` (tiêu đề 75 → precision 1.0, recall 0.8). Bổ sung cặp thực tế của bạn và chạy `python -m src.main dedup calibrate` để hiệu chỉnh tiếp. Bật embeddings đa ngôn ngữ: `pip install sentence-transformers` + `AHI_SEMANTIC_DEDUP=true`.

---

## 17. Bảo mật

- API key chỉ nằm trong GitHub Secrets hoặc biến môi trường/`.env` (đã gitignore); log tự che secret; dashboard và `index.json` không chứa dữ liệu nhạy cảm.
- Chống prompt injection nhiều lớp: dò mẫu, trung hòa thẻ/ký tự ẩn, bọc `<untrusted_source>`, loại nguồn rủi ro cao khỏi ngữ cảnh AI và khỏi danh sách nguồn xác minh, AI không có tool hay secrets, đầu ra chỉ parse như dữ liệu, URL được xác minh với Source Registry.
- HTTP: chặn SSRF (IP nội bộ/link-local/metadata, kể cả qua redirect), giới hạn dung lượng phản hồi, không vượt CAPTCHA/paywall.
- HTML đầu ra được sanitize bằng `nh3` (allowlist thẻ/thuộc tính/class), không script/iframe/inline handler/`javascript:`/tracking.

---

## 18. Kiểm thử

Bộ kiểm thử (pytest + ruff) nằm trong bản phát triển của dự án và **không** đi kèm gói phát hành lên GitHub. Bản phát triển có 750+ test (AI giả lập + web giả lập qua `httpx.MockTransport`, **không tiêu tốn quota**) bao phủ các tình huống của đặc tả: nguồn RSS lỗi, website không có lượt xem, ngày giờ sai định dạng (kể cả chuỗi chỉ có ngày, `GMT+7`, múi giờ viết tắt), cửa sổ 24 giờ trước lúc chạy, bài giống nhau từ nhiều domain, cùng chủ đề hẹp đã viết vài ngày trước, cùng một tác giả trên hai nền tảng (repo GitHub + bài DEV) không tính là hai nguồn độc lập, phân biệt phiên bản sản phẩm khi chống trùng, phân loại tiếng Việt phân biệt dấu, robots.txt có ký tự đại diện, chủ đề đã xử lý nhiều ngày trước, tin cũ bị Topic Analyst loại, bài viết lại nguồn bị chặn, trích dẫn chỉ ở cuối bài (gỡ mã trong danh sách/bảng/chữ đậm), code trong danh sách đánh số, provider hết quota / 429 / 503 / câu trả lời bị cắt cụt / bị chặn an toàn, hết ngân sách thời gian, JSON không hợp lệ, meta 139/140/149/150 ký tự, tiêu đề & slug tiếng Việt, số từ ngoài giới hạn, HTML/code lỗi, URL bịa, prompt injection (kể cả trong tiêu đề trang), hai workflow chạy đồng thời, chạy lại workflow, retention lúc chuyển ngày, các bước chạy qua nửa đêm, lỗi giữa bước ghi bài và ghi chỉ mục, bài không đạt ngưỡng chất lượng, bản sửa tệ hơn bản trước, chia suất & xoay vòng tuyến nội dung qua các ngày, chạy riêng một tuyến (`--track`), prompt thiếu cấu trúc/chuỗi bước trong bài hướng dẫn prompt, repo GitHub spam/nội dung không an toàn/bài tổng hợp tin — cùng kiểm thử tích hợp end-to-end (full/economy/research-only/dry-run). Dữ liệu giả chỉ nằm trong `tests/` và không thể đi vào output thật.

---

## 19. Giới hạn kỹ thuật & chi phí

- **Chưa kiểm thử với AI thật** tại thời điểm bàn giao vì môi trường phát triển không có API key: adapter Gemini đã được kiểm thử với phản hồi mô phỏng đúng định dạng API chính thức. Hãy chạy `providers check --ping` rồi `run --max-articles 1` khi có key.
- Nguồn cần credentials (Reddit, Product Hunt API, Brave/SearXNG) đã có adapter nhưng chưa kiểm thử thực tế.
- Free tier thay đổi theo thời gian và không đảm bảo đủ cho 6 bài/ngày (5 model mạnh × 20 request/ngày ≈ 100 request; bài sau có thể do model Flash-Lite viết); chế độ `auto` chuyển sang `economy` (≈3–7 request/bài thay vì ≈7–11) khi quota thấp. Hạn mức trong `providers.yaml` chỉ là giá trị tham khảo — hãy đối chiếu trang quota của bạn.
- Chủ đề chỉ có 1 nguồn xác minh sẽ không được viết (nhường cho chủ đề dự phòng); những ngày ít tin đa nguồn hoặc ít diễn biến mới có thể cho ra ít hơn 6 bài — đây là chủ đích (không lấy tin của hôm trước để "độn" bài).
- Mỗi lần chạy xét các bài xuất bản trong 24 giờ trước thời điểm chạy (`run.window_hours`); với lịch 1 lần/ngày, các cửa sổ nối tiếp nhau nên không bỏ sót bài. Nếu một lần chạy bị GitHub bỏ lỡ, bài của khoảng đó sẽ không được xét lại (chủ đích: không viết tin cũ) — có thể tăng `window_hours` (tối đa 72) nếu muốn bù.
- Kiểm tra "viết lại tin" và văn phong AI bằng Python là heuristic: ngưỡng được hiệu chỉnh trên bộ bài nháp mẫu (tốt/xấu) và dữ liệu thật một ngày, **chưa** trên bài do model thật viết; danh sách sáo ngữ hữu hạn (từ đồng nghĩa có thể lọt); phát hiện bản dịch cần nguồn có đủ tên riêng/số liệu. Xem `QA_REPORT.md`. Vẫn cần biên tập viên đọc lại trước khi xuất bản.
- Trang chỉ hiển thị bằng JavaScript và prompt dạng ảnh không trích xuất được code/prompt; danh sách giấy phép cho phép tái sử dụng code cố ý nhỏ (không rõ giấy phép = không chép).
- GitHub API không xác thực: 60 request/giờ — đủ cho README/giấy phép của vài repo mỗi lần chạy.
- Trang cần JavaScript để hiển thị, PDF và nội dung sau paywall không được trích xuất toàn văn.
- Search Demand dùng Google Trends RSS (tương đối) — không có search volume tuyệt đối; lượt xem chỉ dùng khi nguồn công bố.
- GitHub Actions miễn phí theo hạn mức phút của tài khoản (repository Private có giới hạn phút/tháng); mỗi lần chạy thường 8–25 phút (xem mục 9).
- Chi phí chỉ phát sinh nếu bạn dùng Gemini API key thuộc project có bật billing và vượt free tier — hãy dùng project không bật billing.

---

## 20. Bản quyền & trách nhiệm biên tập

- Mục tiêu là nội dung hữu ích cho con người theo Google Search Essentials, Helpful Content, chính sách Generative AI Content và Spam Policies — không sản xuất hàng loạt để thao túng xếp hạng, không cam kết lên TOP Google.
- Mọi bài đầu ra là **`draft` hoặc `needs_review`**; chủ website chịu trách nhiệm kiểm duyệt dữ kiện, nhận định, số liệu, trích dẫn và code trước khi xuất bản.
- Hệ thống chỉ lưu metadata và đoạn trích ngắn của nguồn, trích dẫn ngắn có ghi nguồn, phát hiện trùng nguyên văn; không dịch nguyên văn, không spinning. Code/prompt từ nguồn chỉ dùng khi giấy phép cho phép và giữ ghi nhận.
- Ghi nhận vai trò AI ở cuối bài có thể cấu hình (`editorial.ai_disclosure`).
- Mã nguồn phát hành theo giấy phép MIT (`LICENSE`); nội dung thu thập thuộc quyền của chủ sở hữu tương ứng.
