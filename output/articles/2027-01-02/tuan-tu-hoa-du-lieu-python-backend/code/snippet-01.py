import csv
import gzip
import hashlib
import io
import json
import shutil
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

# Dữ liệu mẫu giả lập, không chứa thông tin khách hàng thật
SAMPLE_ORDERS: List[Dict[str, object]] = [
    {"order_id": "ORD-1001", "customer": "Nguyen An", "amount_vnd": 450000, "paid": True},
    {"order_id": "ORD-1002", "customer": "Tran Binh", "amount_vnd": 1250000, "paid": False},
    {"order_id": "ORD-1003", "customer": "Le Chi", "amount_vnd": 890000, "paid": True},
]

def serialize_orders_json(records: List[Dict[str, object]]) -> bytes:
    """Tuần tự hóa tất định (sort_keys=True) để giữ ETag ổn định."""
    text = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return text.encode("utf-8")

def serialize_orders_csv(records: List[Dict[str, object]]) -> bytes:
    """Tuần tự hóa danh sách bản ghi phẳng sang CSV UTF-8."""
    buffer = io.StringIO(newline="")
    fieldnames = ["order_id", "customer", "amount_vnd", "paid"]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in records:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")

def negotiate_media_type(accept_header: Optional[str]) -> Optional[str]:
    """Chọn giữa application/json và text/csv, ưu tiên loại trừ q=0 trước wildcard."""
    supported = ("application/json", "text/csv")
    if not accept_header or accept_header.strip() == "":
        return supported[0]

    parsed_items: List[Tuple[str, float]] = []
    rejected: Set[str] = set()

    for part in accept_header.split(","):
        segments = [seg.strip() for seg in part.split(";") if seg.strip()]
        if not segments:
            continue
        media_type = segments[0].lower()
        q_value = 1.0
        invalid_q = False
        for param in segments[1:]:
            if param.lower().startswith("q="):
                try:
                    q_value = float(param[2:])
                except ValueError:
                    invalid_q = True
                    break
        if invalid_q or not (0.0 <= q_value <= 1.0):
            continue
        if q_value == 0.0:
            rejected.add(media_type)
            continue
        parsed_items.append((media_type, q_value))

    if "*/*" in rejected and not any(mt in supported for mt, _ in parsed_items):
        return None

    candidates: List[Tuple[float, int, str]] = []
    for media_type, q_value in parsed_items:
        if media_type in supported:
            if media_type not in rejected:
                candidates.append((q_value, 2, media_type))
        elif media_type == "text/*":
            if "text/*" not in rejected and "text/csv" not in rejected:
                candidates.append((q_value, 1, "text/csv"))
        elif media_type == "application/*":
            if "application/*" not in rejected and "application/json" not in rejected:
                candidates.append((q_value, 1, "application/json"))
        elif media_type == "*/*":
            for option in supported:
                prefix = f"{option.split('/', 1)[0]}/*"
                if option not in rejected and prefix not in rejected:
                    candidates.append((q_value, 0, option))

    if not candidates:
        return None
    # Ưu tiên q cao nhất, sau đó tới độ cụ thể và thứ tự mặc định của supported
    candidates.sort(
        key=lambda item: (item[0], item[1], -supported.index(item[2])),
        reverse=True,
    )
    return candidates[0][2]

def accepts_gzip(accept_encoding_header: Optional[str]) -> bool:
    """Kiểm tra hỗ trợ nén gzip và chặn wildcard '*' khi gzip bị từ chối q=0."""
    if not accept_encoding_header:
        return False

    rejected: Set[str] = set()
    accepted_gzip = False
    accepted_wildcard = False

    for part in accept_encoding_header.split(","):
        segments = [seg.strip().lower() for seg in part.split(";") if seg.strip()]
        if not segments:
            continue
        name = segments[0]
        if name not in ("gzip", "*"):
            continue
        q_value = 1.0
        invalid_q = False
        for param in segments[1:]:
            if param.startswith("q="):
                try:
                    q_value = float(param[2:])
                except ValueError:
                    invalid_q = True
                    break
        if invalid_q or not (0.0 <= q_value <= 1.0):
            continue
        if q_value == 0.0:
            rejected.add(name)
        elif name == "gzip":
            accepted_gzip = True
        else:
            accepted_wildcard = True

    if "gzip" in rejected:
        return False
    if accepted_gzip:
        return True
    if "*" in rejected:
        return False
    return accepted_wildcard

def compress_file_stream(source_path: Path, destination_path: Path) -> None:
    """Nén tệp theo luồng sang .gz để tránh nạp cả tệp lớn vào RAM."""
    with source_path.open("rb") as src, gzip.open(destination_path, "wb") as dst:
        shutil.copyfileobj(src, dst, length=65536)

class OrdersHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/orders":
            self.send_error(HTTPStatus.NOT_FOUND, "Resource not found")
            return

        media_type = negotiate_media_type(self.headers.get("Accept"))
        if media_type is None:
            self.send_response(HTTPStatus.NOT_ACCEPTABLE)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Vary", "Accept, Accept-Encoding")
            message = "Supported formats: application/json, text/csv\n".encode("utf-8")
            self.send_header("Content-Length", str(len(message)))
            self.end_headers()
            self.wfile.write(message)
            return

        if media_type == "application/json":
            raw_body = serialize_orders_json(SAMPLE_ORDERS)
        else:
            raw_body = serialize_orders_csv(SAMPLE_ORDERS)

        use_gzip = accepts_gzip(self.headers.get("Accept-Encoding"))
        encoding_label = "gzip" if use_gzip else "identity"

        # Gắn nhãn mã hóa vào ETag để tách biệt hai biến thể khác byte trên dây
        digest = hashlib.sha256(raw_body).hexdigest()
        etag = f'"{digest}-{encoding_label}"'

        if_none_match = self.headers.get("If-None-Match")
        if if_none_match:
            client_tags = [tag.strip() for tag in if_none_match.split(",")]
            if "*" in client_tags or etag in client_tags:
                self.send_response(HTTPStatus.NOT_MODIFIED)
                self.send_header("ETag", etag)
                self.send_header("Vary", "Accept, Accept-Encoding")
                self.end_headers()
                return

        if use_gzip:
            body = gzip.compress(raw_body, compresslevel=6, mtime=0)
        else:
            body = raw_body

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{media_type}; charset=utf-8")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", etag)
        # Dùng private vì dữ liệu đơn hàng thật gắn với từng người dùng xác thực
        self.send_header("Cache-Control", "private, max-age=60")
        self.send_header("Vary", "Accept, Accept-Encoding")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return

def run_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    server = ThreadingHTTPServer((host, port), OrdersHandler)
    print(f"Serving on http://{host}:{port}/orders")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Shutting down server")
    finally:
        server.server_close()

if __name__ == "__main__":
    run_server()
