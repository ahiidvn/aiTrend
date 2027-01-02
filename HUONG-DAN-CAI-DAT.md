# Hướng dẫn cài đặt aHí Editorial Intelligence trên GitHub Actions

Tài liệu này hướng dẫn từng bước đưa hệ thống lên GitHub và cho nó tự chạy **1 lần/ngày lúc 17:00 giờ Việt Nam**. Bạn **không cần** máy chủ, database hay dịch vụ trả phí; chỉ cần một tài khoản GitHub và một Gemini API key miễn phí.

> Thời gian thực hiện: khoảng 20–30 phút cho lần đầu.

---

## Mục lục

1. [Gói này gồm những gì](#1-gói-này-gồm-những-gì)
2. [Chuẩn bị](#2-chuẩn-bị)
3. [Bước 1 — Tạo repository Private](#bước-1--tạo-repository-private)
4. [Bước 2 — Tải mã nguồn lên GitHub](#bước-2--tải-mã-nguồn-lên-github)
5. [Bước 3 — Cấu hình quyền GitHub Actions](#bước-3--cấu-hình-quyền-github-actions)
6. [Bước 4 — Lấy AI API key miễn phí](#bước-4--lấy-ai-api-key-miễn-phí)
7. [Bước 5 — Khai báo Secrets](#bước-5--khai-báo-secrets)
8. [Bước 6 — Khai báo Variables (tùy chọn)](#bước-6--khai-báo-variables-tùy-chọn)
9. [Bước 7 — Chạy thử](#bước-7--chạy-thử)
10. [Bước 8 — Xem kết quả & dashboard](#bước-8--xem-kết-quả--dashboard)
11. [Bước 9 — Đưa bài lên Blogger](#bước-9--đưa-bài-lên-blogger)
12. [Chạy trên máy cá nhân (tùy chọn)](#chạy-trên-máy-cá-nhân-tùy-chọn)
13. [Tùy chỉnh thường gặp](#tùy-chỉnh-thường-gặp)
14. [Cập nhật mã nguồn về sau](#cập-nhật-mã-nguồn-về-sau)
15. [Hạn mức & chi phí](#hạn-mức--chi-phí)
16. [Xử lý sự cố](#xử-lý-sự-cố)
17. [Danh sách kiểm tra cuối cùng](#danh-sách-kiểm-tra-cuối-cùng)

---

## 1. Gói này gồm những gì

```
uploadGitHub/
├── .github/workflows/
│   └── editorial-pipeline.yml   # workflow duy nhất: lịch 17:00 VN mỗi ngày + chạy tay có tham số
├── config/                      # toàn bộ cấu hình YAML (nguồn, danh mục, xếp hạng, AI + hạn mức Gemini theo model, Blogger…)
├── prompts/                     # hồ sơ biên tập aHí + prompt của 7 giai đoạn biên tập
├── editorial-samples/README.md  # nơi đặt bài mẫu văn phong của bạn
├── src/                         # mã nguồn Python của ứng dụng
├── data/{cache,history,state}/  # chỉ có .gitkeep — hệ thống tự ghi khi chạy
├── output/.gitkeep              # bài viết, index.json, bảng tin README.md, dashboard.html do pipeline tự tạo
├── requirements.txt             # thư viện workflow cài khi chạy
├── requirements-optional.txt    # thư viện tùy chọn (so khớp ngữ nghĩa) — workflow dùng làm khóa cache pip
├── .gitignore, .gitattributes, LICENSE
├── README.md                    # trang giới thiệu repository (tài liệu kỹ thuật)
└── HUONG-DAN-CAI-DAT.md         # tài liệu này
```

Gói dành cho repository **Private** chạy **chỉ bằng GitHub Actions**, nên chỉ chứa những gì workflow *Editorial Pipeline* cần. **Không** có: workflow kiểm thử (*Tests*) và bộ test, workflow công khai dashboard qua GitHub Pages, tệp dành cho lập trình viên (`pyproject.toml`, `requirements-dev.txt`, `.env.example`), môi trường ảo `.venv`, tệp `.env`/API key, cache HTTP, lịch sử chủ đề, trạng thái quota, bài viết/báo cáo của các lần chạy thử, công cụ đóng gói, tài liệu đặc tả/kế hoạch/báo cáo QA nội bộ.

**Dữ liệu sạch** — `data/` và `output/` chỉ có `.gitkeep`. Không có dashboard dựng sẵn: sau lần chạy đầu tiên, pipeline tự tạo `output/index.json`, bảng tin `output/README.md`, `output/dashboard.html` và các thư mục `output/articles`, `output/research`, `output/reports` — dữ liệu đầu ra giữ nguyên như ứng dụng sinh ra.

---

## 2. Chuẩn bị

| Cần có | Ghi chú |
|---|---|
| Tài khoản GitHub | Gói miễn phí là đủ. |
| Công cụ tải mã lên | **GitHub Desktop** (dễ nhất, [desktop.github.com](https://desktop.github.com)) **hoặc** Git for Windows (`winget install --id Git.Git -e`). |
| 1 Gemini API key miễn phí | Tạo tại **Google AI Studio** trong project không bật billing. Hệ thống **chỉ** dùng Gemini API free tier. |
| (Tùy chọn) Python 3.12 | Chỉ cần nếu muốn chạy thử trên máy cá nhân. |

---

## Bước 1 — Tạo repository Private

1. Đăng nhập GitHub → nút **New** (hoặc mở `https://github.com/new`).
2. **Repository name**: ví dụ `ahi-editorial-intelligence`.
3. Chọn **Private** (bắt buộc nên làm: bài viết là bản nháp chưa kiểm duyệt; repository Public sẽ công khai mọi bản nháp ngay khi được commit, và **không xóa được khỏi lịch sử Git** chỉ bằng cách xóa tệp).
4. **KHÔNG** tick *Add a README*, *.gitignore* hay *license* (gói đã có sẵn; tick vào sẽ gây xung đột lần đẩy đầu tiên).
5. Nhấn **Create repository**.

---

## Bước 2 — Tải mã nguồn lên GitHub

Chọn **một** trong hai cách.

### Cách A — GitHub Desktop (khuyến nghị, không cần dòng lệnh)

1. Cài và đăng nhập GitHub Desktop.
2. **File → Add local repository…** → chọn thư mục `uploadGitHub`. Desktop báo "This directory does not appear to be a Git repository" → nhấn **create a repository**.
   - *Name*: giữ nguyên; **bỏ tick** *Initialize this repository with a README*; *Git ignore*: **None**; *License*: **None** (gói đã có sẵn) → **Create repository**.
3. Ở cột trái kiểm tra danh sách tệp: phải thấy `.github/workflows/…`, `src/…`, `config/…`; **không** được có `.env`.
4. Ô *Summary* nhập `Khởi tạo aHí Editorial Intelligence` → **Commit to main**.
5. Nhấn **Publish repository** → đặt tên, **tick Keep this code private** → **Publish repository**. Với cách này có thể bỏ qua Bước 1 (Desktop tự tạo repository Private).
   - Nếu đã tạo repository trống ở Bước 1 cùng tên, Desktop sẽ báo trùng: vào **Repository → Repository settings… → Remote**, dán `https://github.com/<tài-khoản>/<repo>.git` → **Save** → nhấn **Publish branch**.

### Cách B — Git dòng lệnh (PowerShell)

```powershell
cd C:\Projects\aHi-Editorial-Intelligence\uploadGitHub
git init
git config user.name  "Tên của bạn"
git config user.email "email-cua-ban@example.com"
git add .
git status            # kiểm tra: KHÔNG có .env, có .github/workflows/
git commit -m "Khởi tạo aHí Editorial Intelligence"
git branch -M main
git remote add origin https://github.com/<tài-khoản>/<repo>.git
git push -u origin main
```

Lần đầu `git push` sẽ mở cửa sổ đăng nhập GitHub (Git Credential Manager) — đăng nhập bằng trình duyệt là xong.

> **Lưu ý khi dùng Personal Access Token (PAT)** thay vì đăng nhập trình duyệt: token phải có quyền **`workflow`** (classic) hoặc **Workflows: Read and write** (fine-grained), nếu không GitHub sẽ từ chối đẩy thư mục `.github/workflows/` với lỗi *refusing to allow a Personal Access Token to create or update workflow*.

> Không khuyến nghị kéo-thả tệp qua giao diện web: giới hạn 100 tệp mỗi lần và dễ bỏ sót thư mục ẩn `.github`.

Sau khi đẩy xong, mở repository trên GitHub: tab **Code** phải thấy thư mục `.github`, `config`, `src`…; tab **Actions** thấy workflow *Editorial Pipeline* (chạy theo lịch hoặc chạy tay ở Bước 7, không tự chạy khi đẩy mã).

---

## Bước 3 — Cấu hình quyền GitHub Actions

Vào repository → **Settings → Actions → General**:

1. **Actions permissions**: chọn *Allow all actions and reusable workflows*, hoặc chặt chẽ hơn: *Allow <tài-khoản>, and select non-<tài-khoản>, actions…* + tick **Allow actions created by GitHub** (mọi action trong workflow đều là action chính thức `actions/*`, đã ghim theo commit SHA).
2. **Workflow permissions**: chọn **Read and write permissions** → **Save**. Workflow cần quyền ghi để commit bài viết vào `output/`; quyền thực tế vẫn được giới hạn trong job (`contents: write`).
3. Không cần bật *Allow GitHub Actions to create and approve pull requests*.

Nếu nhánh `main` có **branch protection** bắt buộc Pull Request, bot sẽ không đẩy được kết quả — hãy cho phép `github-actions[bot]` bỏ qua quy tắc hoặc không bật protection cho nhánh này.

---

## Bước 4 — Lấy Gemini API key miễn phí

Hệ thống **chỉ dùng Google Gemini API (free tier)** — không dùng Groq, OpenRouter, GitHub Models, OpenAI, Claude hay bất kỳ dịch vụ AI nào khác.

1. Mở [aistudio.google.com/apikey](https://aistudio.google.com/apikey) → **Create API key**.
2. Chọn/tạo **project mới không bật billing** (project có billing sẽ bị tính phí khi vượt free tier).
3. Sao chép key để dùng ở Bước 5.

Router dùng 7 model theo đúng thứ tự dưới đây (`config/providers.yaml → model_preferences`); model hết hạn mức ngày hoặc quá tải → tự chuyển model kế tiếp:

| Thứ tự | Model | Free tier (request/phút · token/phút · request/ngày) |
|---|---|---|
| 1 | `gemini-helium` | 5 · 250K · 20 |
| 2 | `gemini-4-hydrogen` | 5 · 250K · 20 |
| 3 | `gemini-3.8-flash` | 5 · 250K · 20 |
| 4 | `gemini-3.6-flash` | 5 · 250K · 20 |
| 5 | `gemini-3-flash-preview` | 5 · 250K · 20 |
| 6 | `gemini-3.5-flash-lite` | 15 · 250K · 500 |
| 7 | `gemini-3.1-flash-lite` | 15 · 250K · 500 |

Hạn mức do Google quyết định và có thể thay đổi — đối chiếu bảng *Rate limits* trong AI Studio rồi chỉnh `config/providers.yaml → model_limits` nếu khác (mục [Hạn mức & chi phí](#hạn-mức--chi-phí)).

**Không dùng** gói Gemini trong ứng dụng/Google One thay cho API (không bao gồm API), không dùng API không chính thức hay cookie.

---

## Bước 5 — Khai báo Secrets

Repository → **Settings → Secrets and variables → Actions → tab Secrets → New repository secret**. Tên phải viết **đúng chính xác** (chữ hoa):

| Name | Value | Bắt buộc? |
|---|---|---|
| `GEMINI_API_KEY` | key từ Google AI Studio | **Bắt buộc** |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | ứng dụng Reddit (script) | Tùy chọn — thiếu thì bỏ qua nguồn Reddit |
| `PRODUCTHUNT_TOKEN` | developer token Product Hunt | Tùy chọn — thiếu thì dùng RSS công khai |
| `BRAVE_SEARCH_API_KEY` hoặc `SEARXNG_BASE_URL` | web search cho Research Engine | Tùy chọn |

Bảo mật: không dán key vào tệp nào trong repository, không gửi key qua issue/commit. Secrets được che (`***`) trong log và chỉ cấp cho bước workflow cần dùng.

---

## Bước 6 — Khai báo Variables (tùy chọn)

Cùng trang, **tab Variables → New repository variable**. Không khai báo = dùng giá trị mặc định an toàn:

| Variable | Mặc định | Ý nghĩa |
|---|---|---|
| `MAX_ARTICLES_PER_RUN` | `6` | Số bài tối đa mỗi lần chạy (trần cứng 6) |
| `MAX_RETRIES` | `3` | Số lần thử lại HTTP |
| `GEMINI_MODEL` | (trống) | Ghim model đầu tiên (một trong 7 model ở Bước 4); để trống = theo thứ tự ở Bước 4. Model ghim hết hạn mức thì vẫn tự chuyển model kế tiếp |

Nếu repository trước đây đã có secret `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `HF_TOKEN`, `GH_MODELS_TOKEN`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` hoặc variable `FREE_ONLY`, `ALLOW_PAID_API`, `MAX_DAILY_COST_USD`, `PAID_API_BUDGET_CONFIRMED`, `GROQ_MODEL`, `OPENROUTER_MODEL`, `GH_MODELS_MODEL`, `HF_MODEL`… hãy **xóa** chúng — hệ thống không còn đọc.

---

## Bước 7 — Chạy thử

### 7.1. Dry-run (không gọi AI, không ghi kết quả)

1. Tab **Actions → Editorial Pipeline → Run workflow**.
2. Để mặc định, chỉ tick **Dry-run** → **Run workflow**.
3. Mở lần chạy → cuộn xuống **Summary**: thấy số nguồn OK, số ứng viên trong 24 giờ qua, 3 chủ đề được chọn kèm Trend Score. Bước *4. Load configuration* cho biết `GEMINI_API_KEY` đã được nhận hay chưa (không in giá trị key) và bảng hạn mức Gemini theo model.

### 7.2. Chạy thật 1 bài

1. **Run workflow** lần nữa: *Maximum articles* = `1`, **bỏ tick** Dry-run.
2. Thời gian: thường 8–25 phút, tối đa khoảng 50 phút tùy tốc độ AI miễn phí (xem [Hạn mức & chi phí](#hạn-mức--chi-phí)).
3. Khi xong, bot `github-actions[bot]` tạo commit *"chore(editorial): kết quả lần chạy …"* chứa `output/` và `data/`.
4. Job Summary cho biết: bài viết, Quality Score, số từ, độ dài meta, model Gemini đã dùng, cảnh báo.

### 7.3. Lịch tự động

Không cần làm gì thêm: workflow tự chạy **mỗi ngày lúc 10:00 UTC = 17:00 giờ Việt Nam** trên nhánh mặc định (`main`). GitHub có thể khởi chạy trễ vài phút đến vài chục phút khi tải cao; độ trễ được ghi trong báo cáo.

Mỗi lần chạy viết **tối đa 6 bài**, chia theo **tuyến nội dung** (`config/tracks.yaml`):

- **2 bài Tin mới trong ngày** — chủ đề có diễn biến mới trong **24 giờ trước thời điểm chạy** (như trước).
- **1 bài cho mỗi tuyến chuyên đề** (4 tuyến): *Thủ thuật Blogger template*, *Prompt AI & Tự động hóa*, *Kỹ thuật & Kiến thức lập trình* (nguồn trong 7 ngày, còn đúng, chưa viết) và *Góc nhìn aHí* (bài quan điểm về chủ đề được ≥ 2 nhà xuất bản độc lập bàn luận trong 72 giờ). Mỗi tuyến chuyên đề tối đa 2 bài/ngày (để nhận suất nhường); khi giảm `max_articles`, tuyến nào ít bài nhất (hôm nay, rồi các ngày trước) được ưu tiên.
- Tuyến không có chủ đề đạt chuẩn thì **không viết cho đủ**: suất được nhường cho tuyến khác có chủ đề đạt chuẩn, hoặc bỏ trống. Mọi bài vẫn phải qua đủ Quality Gate (≥ 85 điểm, 1800–3000 từ, meta 140–149 ký tự, chỉ dữ kiện đã kiểm chứng) và chỉ ở trạng thái `draft`/`needs_review`.

Xem kế hoạch chia suất của lần chạy kế tiếp: `python -m src.main tracks` (chạy local).

### Tham số khi chạy tay

| Tham số | Ý nghĩa |
|---|---|
| Category | `all` hoặc một danh mục (`web-design`, `blogger`, `ai-news`, `ai-tools`, `prompt-engineering`, `programming`, `useful-apps`, `tech-stories`, `tech-perspectives`) |
| Track | `auto` (mặc định — chia suất theo `config/tracks.yaml`) hoặc chỉ viết cho một tuyến: `daily-news` (Tin mới trong ngày), `blogger-template` (Thủ thuật Blogger template), `ai-prompt-automation` (Prompt AI & Tự động hóa), `programming-tech` (Kỹ thuật & Kiến thức lập trình), `ahi-perspective` (Góc nhìn aHí) |
| Target date | `YYYY-MM-DD`; để trống = hôm nay (giờ Việt Nam). Chỉ nhận ngày trong 3 ngày lưu trữ (hôm nay và 2 ngày trước), không nhận ngày tương lai. Ngày trong quá khứ: xét 24 giờ tính đến cuối ngày đó |
| Maximum articles | 0–6 (mặc định 6) |
| Gemini model | `auto` (theo thứ tự ở Bước 4) hoặc chọn một trong 7 model để dùng trước; hết hạn mức thì tự chuyển model kế tiếp |
| Dry-run | Chỉ thu thập & xếp hạng, không gọi AI, không commit |
| Research-only | Nghiên cứu và lưu dossier, không viết bài |

---

## Bước 8 — Xem kết quả & dashboard

Mỗi bài nằm trong `output/articles/YYYY-MM-DD/<slug>/`:

| Tệp | Nội dung |
|---|---|
| `article.md` | Bài viết Markdown; nguồn tham khảo **chỉ ở cuối bài** |
| `article.html` | HTML sẵn sàng dán vào Blogger (đã lọc an toàn, đúng class của template ahi.id.vn) |
| `metadata.json` | Tiêu đề, slug, meta description 140–149 ký tự, tags, từ khóa, điểm… |
| `research.json` | Dossier nghiên cứu, nguồn đã xác minh, `citation_map` (đoạn nào dựa trên nguồn nào — để bạn kiểm chứng) |
| `quality-report.json` | Điểm 100 theo 7 tiêu chí, các kiểm tra đạt/không đạt, việc cần kiểm tra thủ công |

**📊 Bảng tin biên tập (cách nhanh nhất):** sau lần chạy đầu tiên, trên GitHub mở tab **Code → thư mục `output/`** — GitHub tự hiển thị trang `output/README.md` (do pipeline tạo) ngay bên dưới danh sách tệp (dùng được với repository Private). Trang có: tổng quan số bài và điểm chất lượng, lần chạy gần nhất, bảng bài viết theo ngày (bấm tiêu đề để đọc bài, kèm liên kết HTML Blogger/metadata/báo cáo chất lượng/nghiên cứu), khối **"thông tin đăng Blogger"** của từng bài (slug, mô tả tìm kiếm, nhãn, từ khóa, gợi ý ảnh, nguồn, lý do chưa đạt), chủ đề chỉ nghiên cứu và lịch sử chạy. Không cần mở từng tệp JSON.

**Dashboard tương tác** (`output/dashboard.html` — lọc/tìm kiếm, xem trước HTML, nút sao chép), không cần GitHub Pages:

- Cách nhanh: mở tệp `output/dashboard.html` trên GitHub → nút **Download raw file** → mở bằng trình duyệt (dữ liệu đã nhúng sẵn, không cần mạng).
- Hoặc `git pull` (GitHub Desktop: **Fetch origin → Pull**) rồi mở `output/dashboard.html` trên máy.

Hệ thống chỉ giữ bài của **hôm nay và 2 ngày trước**; chỉ mục lịch sử chủ đề (`data/history/topics.jsonl`) được giữ vĩnh viễn để không viết lại chủ đề cũ.

---

## Bước 9 — Đưa bài lên Blogger

1. Chọn bài trạng thái **`draft`** (đạt chuẩn) trong dashboard; đọc kỹ *Báo cáo chất lượng* và *Nguồn tham khảo*. Bài **`needs_review`** cần biên tập thêm theo danh sách lý do.
2. Blogger → **Bài đăng mới** → nhập tiêu đề.
3. Chuyển trình soạn thảo sang **Chế độ xem HTML** → dán nội dung `article.html` (nút *Sao chép HTML cho Blogger* trong dashboard).
4. **Cài đặt bài đăng**: *Liên kết cố định → Liên kết cố định tùy chỉnh* = `slug`; *Mô tả tìm kiếm* = `meta_description`; *Nhãn* = `tags`.
5. Tạo ảnh đại diện theo `featured_image_prompt`, alt = `featured_image_alt`.
6. Kiểm chứng lại dữ kiện, số liệu, nhận định, code (dùng `citation_map` trong `research.json` để tra nguồn từng đoạn) rồi mới xuất bản.

Hệ thống **không tự đăng bài** lên Blogger.

---

## Chạy trên máy cá nhân (tùy chọn)

Gói này dành cho GitHub Actions; nếu vẫn muốn thử trên máy (Python 3.12):

```powershell
cd <thư-mục-repository>
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1          # nếu bị chặn: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
$env:GEMINI_API_KEY = "<key>"         # chỉ đặt trong phiên PowerShell, KHÔNG ghi vào tệp nào của repository

python -m src.main config check       # kiểm tra cấu hình + prompt
python -m src.main providers check    # Gemini key đã sẵn sàng chưa + hạn mức theo model (không in key)
python -m src.main tracks             # tuyến nội dung + số suất của lần chạy kế tiếp
python -m src.main run --dry-run      # thu thập + xếp hạng, không gọi AI
python -m src.main run --max-articles 1
python -m src.main run --track blogger-template --max-articles 1   # chỉ viết 1 bài thủ thuật Blogger
```

Nếu chạy local rồi đẩy kết quả lên, hãy **pull trước** để tránh xung đột với commit của bot.

---

## Tùy chỉnh thường gặp

| Muốn… | Sửa ở đâu |
|---|---|
| Đổi giờ chạy | Chỉ sửa `cron` trong `.github/workflows/editorial-pipeline.yml` (giờ **UTC** = giờ VN − 7; ví dụ 08:00 VN = `0 1 * * *`). Không cần sửa cấu hình nào khác: cửa sổ 24 giờ và bộ ghi nhận chạy trễ đều tự theo lịch mới |
| Thêm/tắt nguồn | `config/sources.yaml` (`enabled: true/false`); kiểm tra bằng `python -m src.main sources check --id <id>` |
| Từ khóa/danh mục | `config/categories.yaml` |
| Trọng số Trend Score | `config/ranking.yaml` |
| Thứ tự model Gemini, hạn mức từng model | `config/providers.yaml` (`model_preferences`, `model_limits`) |
| Hạn mức Gemini (khi Google đổi bảng *Rate limits by model*) | `config/providers.yaml → gemini → model_limits` (RPM/TPM/RPD của từng model; `rpd: 0` = không dùng model đó) |
| Văn phong aHí | `prompts/editorial-persona.md`; thêm bài mẫu vào `editorial-samples/*.md` |
| Kiểu trích dẫn | `config/blogger.yaml → citation_style`: `end_only` (mặc định — chỉ có "Nguồn tham khảo" cuối bài) hoặc `numeric` (hiện số `[1]` trong bài) |
| Khoảng thời gian lấy bài | `config/settings.yaml → run.window_hours` (mặc định 24 = bài đăng trong 24 giờ trước thời điểm chạy; tối đa 72) — áp dụng cho tuyến *Tin mới trong ngày*; cửa sổ của các tuyến khác: `window_hours` trong `config/tracks.yaml` |
| Tuyến nội dung (số suất, hạn mức/ngày, danh mục, định hướng, tiêu chí bắt buộc, nhãn Blogger) | `config/tracks.yaml` (chú thích đầu tệp giải thích từng trường). Đổi `id` tuyến thì sửa cả danh sách `track` trong `.github/workflows/editorial-pipeline.yml`. Tắt toàn bộ để quay về chế độ chỉ tin trong ngày: `enabled: false` hoặc biến `AHI_TRACKS=false` |
| Mức chặt chống "viết lại tin" | `config/settings.yaml → editorial.min_analysis_ratio` (0,35) và `editorial.max_source_dominance` (0,6) |
| Tìm bài của báo khác về cùng sự việc (để đủ 2 nguồn độc lập) | `config/settings.yaml → research.use_news_search` (mặc định `true`, Bing News RSS miễn phí, không cần key) |
| Số chủ đề dự phòng mỗi lần chạy | `config/ranking.yaml → selection.reserve_size` (mặc định 7 — chỉ được nghiên cứu khi chủ đề trước bị loại/thiếu nguồn, không tốn quota AI nếu không dùng) |
| Thời hạn chặn chủ đề bị Topic Analyst loại | `config/settings.yaml → deduplication.rejected_expiry_days` (mặc định 14 ngày; bài đã viết luôn bị chặn) |
| Ngân sách thời gian bước viết | `config/settings.yaml → run.generate_budget_minutes` (90) — giữ nhỏ hơn `timeout-minutes` của bước 9-11 ít nhất 15 phút; `run.total_budget_minutes` (120) là trần của cả lần chạy tính từ lúc thu thập — giữ nhỏ hơn `timeout-minutes` của job (150) ít nhất 20 phút |

Sau mỗi lần sửa cấu hình/prompt: chạy một lần **Dry-run** trên Actions (bước *4. Load configuration* báo lỗi cấu hình nếu có).

---

## Cập nhật mã nguồn về sau

- Bot commit kết quả mỗi ngày (sau 17:00), nên **luôn pull trước khi sửa** (GitHub Desktop: *Fetch origin → Pull origin*; dòng lệnh: `git pull --rebase`).
- Sửa xong → commit → push → chạy một lần **Dry-run** để kiểm tra.
- Workflow không bao giờ force-push. Nếu lần đẩy của bot bị từ chối 3 lần (do bạn đẩy cùng lúc), bước 14 báo lỗi và lần chạy sau sẽ commit lại.

---

## Hạn mức & chi phí

- **GitHub Actions**: repository Private của tài khoản Free có **2.000 phút/tháng** (runner Linux). Thời gian đo ngày 30/11–01/12/2026 (3 bài/lần) và 01/01/2027 (74 nguồn): khởi động job ~0,5–1,5 phút; thu thập 74 nguồn ~1–5 phút; xếp hạng + nghiên cứu 6 chủ đề ~1–3 phút; phần AI ~5 phút/bài (tối đa ~14 phút/bài nếu phải sửa 2 lần ở tốc độ chậm); hoàn tất & commit < 30 giây. Với **6 bài: tổng thường gặp 25–50 phút, tối đa ~120 phút** → 1 lần/ngày ≈ 750–3.000 phút/tháng, **có thể vượt 2.000 phút của repository Private gói Free** — dùng repository Public (không giới hạn phút) hoặc giảm `max_articles` / `MAX_ARTICLES_PER_RUN` xuống 3–4 nếu repository là Private. Theo dõi ở **Settings → Billing and plans → Usage** (của tài khoản). Khi hết phút miễn phí, workflow sẽ không chạy được cho tới kỳ sau, trừ khi bạn đã cấu hình ngân sách chi tiêu cho Actions trong phần Billing — hãy kiểm tra thiết lập này nếu muốn chắc chắn không phát sinh phí.
- **AI (Gemini free tier)**: hạn mức tính theo **project + từng model** và reset lúc 0h giờ Thái Bình Dương (14h/15h giờ Việt Nam). Đã cấu hình cho 7 model (xem bảng ở Bước 4): `gemini-helium`, `gemini-4-hydrogen` và 3 model **Flash** (3.8, 3.6, 3-preview) mỗi model 5 request/phút · 250K token/phút · **20 request/ngày**; 2 model **Flash-Lite** (3.5, 3.1) mỗi model 15 · 250K · **500 request/ngày**. Model không có trong danh sách sẽ không bao giờ được gọi. Sáu bài/ngày cần khoảng 60–120 request: hệ thống dùng model đầu danh sách tới khi đủ 20 request/ngày, rồi **tự chuyển** sang model kế tiếp và cuối cùng sang Flash-Lite — không gửi request chắc chắn bị từ chối. Bảng hạn mức nằm ở `config/providers.yaml → gemini → model_limits`; nếu Google đổi số, sửa đúng các dòng đó (log lỗi 429 ghi lại hạn mức thật Google áp dụng, ví dụ `GenerateRequestsPerDayPerProjectPerModel-FreeTier=20 (gemini-3.8-flash)`). Khi mọi model đều hết hạn mức, hệ thống lưu nghiên cứu và **không** tạo nội dung giả; chế độ `auto` tự chuyển sang `economy` (ít request hơn) khi số request còn lại trong ngày thấp.
- Job có timeout 150 phút; bước viết bài tự dừng nhận chủ đề mới sau 90 phút (hoặc khi cả lần chạy đã quá 120 phút) để luôn kịp lưu kết quả.
- **Quota AI miễn phí**: 6 bài/lần cần khoảng gấp đôi số request so với 3 bài. 5 model mạnh của Gemini Free tier có tổng khoảng 100 request/ngày (20 mỗi model), nên các bài sau có thể do model Flash-Lite viết và chế độ `auto` có thể chuyển sang `economy`; bài nào không đạt chuẩn vẫn chỉ là `needs_review`, không bao giờ hạ chuẩn để đủ 6 bài. Muốn chắc chắn mỗi bài do model mạnh viết: giảm `MAX_ARTICLES_PER_RUN` xuống 3–4.

---

## Xử lý sự cố

| Hiện tượng | Nguyên nhân & cách xử lý |
|---|---|
| Bước 14 lỗi `403` / `Permission to … denied to github-actions[bot]` | Chưa bật **Read and write permissions** (Bước 3) hoặc branch protection chặn bot. |
| `refusing to allow a Personal Access Token to create or update workflow` khi push | PAT thiếu quyền `workflow` — dùng GitHub Desktop/đăng nhập trình duyệt hoặc tạo PAT có quyền này. |
| Summary ghi *AI: exhausted_or_unconfigured* | Chưa có secret AI nào đúng tên, key sai, hoặc hết hạn mức ngày. Kiểm tra bước *4. Load configuration*; chủ đề đã nghiên cứu được lưu ở `data/state/pending-topics.json`. |
| Lỗi `429` / *quota* của Gemini | Hệ thống giãn request theo hạn mức RPM/TPM của từng model; khi một model đủ hạn mức ngày (theo cấu hình hoặc do Google báo), tự chuyển sang model Gemini kế tiếp theo thứ tự ở Bước 4 (helium → … → Flash-Lite). Nếu 429 vẫn lặp lại, so bảng *Rate limits by model* trong AI Studio với `config/providers.yaml → model_limits` (log ghi hạn mức Google áp dụng). |
| Không chọn được chủ đề / ít hơn 6 bài | Bình thường vào ngày ít tin: hệ thống chỉ dùng bài **xuất bản trong 24 giờ trước thời điểm chạy**, cần ≥ 2 nguồn độc lập có toàn văn mỗi chủ đề (trang web và tài khoản GitHub/Hugging Face của cùng một hãng chỉ tính là một) và không "độn" tin cũ. Hệ thống tự tìm bài của báo khác đưa cùng sự việc và thử tới 7 chủ đề dự phòng; bài blog/thông cáo mà không báo nào khác đưa lại sẽ không được viết. |
| Bài ở trạng thái `needs_review` | Chưa đạt Quality Gate sau 2 lần sửa (hệ thống giữ bản tốt nhất trong các bản nháp); đọc `failure_reasons` trong `quality-report.json`. Lý do thường gặp: phụ thuộc một nguồn, tỷ lệ phân tích thấp, số từ, meta, lỗi nghiêm trọng Critical Reviewer nêu chưa được sửa. |
| Chủ đề bị bỏ với lý do "nguồn xác minh có toàn văn" | Chủ đề chỉ có tóm tắt RSS hoặc trang bị chặn (paywall, robots.txt) — không đủ căn cứ để viết 1.800+ từ, hệ thống nhường cho chủ đề dự phòng. |
| Lịch không tự chạy | Workflow phải nằm trên nhánh mặc định; kiểm tra tab Actions có bị tắt không. Repository **Public** không hoạt động 60 ngày bị GitHub tự tắt lịch — bấm *Enable workflow*. |
| Bước *4. Load configuration* lỗi sau khi bạn sửa cấu hình/prompt | Log ghi tệp và khóa YAML sai — sửa rồi chạy lại Dry-run. |
| Nguồn nào đó liên tục lỗi | Xem `data/state/source-health.json`; nguồn lỗi 3 lần liên tiếp tạm ngưng 12 giờ (circuit breaker). Có thể tắt trong `config/sources.yaml`. |
| Lỡ commit API key | Thu hồi (revoke) key ngay trong Google AI Studio và tạo key mới — xóa tệp không xóa được key khỏi lịch sử Git. |

---

## Danh sách kiểm tra cuối cùng

- [ ] Repository là **Private**; không có tệp `.env` trên GitHub.
- [ ] Thư mục `.github/workflows/` đã lên GitHub; tab Actions thấy *Editorial Pipeline*.
- [ ] **Settings → Actions → General → Workflow permissions = Read and write**.
- [ ] Có ít nhất một secret AI (ví dụ `GEMINI_API_KEY`).
- [ ] Dry-run ✅ — Summary có chủ đề trong 24 giờ qua.
- [ ] Chạy thật 1 bài ✅ — có commit của `github-actions[bot]` và thư mục `output/articles/<ngày>/<slug>/`.
- [ ] Mở thư mục `output/` trên GitHub thấy **Bảng tin biên tập** (có sau lần chạy thật đầu tiên).
- [ ] Đã đọc mục [Hạn mức & chi phí](#hạn-mức--chi-phí).
