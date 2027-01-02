# Bài viết mẫu của aHí (editorial samples)

Thư mục này chứa các bài viết mẫu **do chủ website cung cấp** để hệ thống học đặc điểm văn phong,
cách tổ chức nội dung và phương pháp lập luận của aHí. Nội dung mẫu chỉ được đưa vào prompt của
Stage 4 (Expert Writer) như tài liệu tham khảo văn phong — **không** được sao chép vào bài mới.

## Cách thêm bài mẫu

1. Tạo tệp `.md` (hoặc `.txt`) cho mỗi bài, ví dụ `chatgpt-claude-chien-luoc.md`.
2. Nội dung: bài viết hoàn chỉnh dạng Markdown (có thể giữ heading `##`). Không cần front matter.
3. Nên chọn 2–5 bài tiêu biểu cho các thể loại khác nhau (phân tích, hướng dẫn, prompt).
4. Tổng dung lượng đưa vào prompt bị giới hạn bởi `editorial.samples_max_chars` trong
   `config/settings.yaml` (mặc định 6.000 ký tự) để tiết kiệm token; hệ thống lấy phần đầu của
   các bài theo thứ tự tên tệp.

Có thể nhập nhanh bài từ chính website ahi.id.vn của bạn (Blogger feed công khai):

```bash
python -m src.main samples import --max-posts 3
```

Tệp bắt đầu bằng dấu `_` hoặc tên `README.md` sẽ bị bỏ qua.
