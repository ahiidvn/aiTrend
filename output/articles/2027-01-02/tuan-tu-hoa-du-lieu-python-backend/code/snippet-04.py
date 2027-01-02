import csv
import gzip
import io
import json
import statistics
import time
from typing import Callable, Dict, List, Tuple

def make_sample_records(count: int) -> List[Dict[str, object]]:
    statuses = ("pending", "paid", "shipped", "refunded")
    return [
        {
            "order_id": f"ORD-{i:06d}",
            "customer_segment": "retail" if i % 3 else "business",
            "status": statuses[i % len(statuses)],
            "amount_vnd": 100000 + (i * 17500) % 2500000,
            "note": "standard delivery window",
        }
        for i in range(count)
    ]

def encode_json(records: List[Dict[str, object]]) -> bytes:
    return json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

def decode_json(data: bytes) -> List[Dict[str, object]]:
    return json.loads(data.decode("utf-8"))

def encode_csv(records: List[Dict[str, object]]) -> bytes:
    buffer = io.StringIO(newline="")
    fieldnames = ["order_id", "customer_segment", "status", "amount_vnd", "note"]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return buffer.getvalue().encode("utf-8")

def decode_csv(data: bytes) -> List[Dict[str, str]]:
    buffer = io.StringIO(data.decode("utf-8"), newline="")
    return list(csv.DictReader(buffer))

def measure_format(
    name: str,
    records: List[Dict[str, object]],
    encoder: Callable[[List[Dict[str, object]]], bytes],
    decoder: Callable[[bytes], object],
    rounds: int = 15,
) -> Tuple[str, int, int, float, float]:
    raw_bytes = encoder(records)
    gzipped_bytes = gzip.compress(raw_bytes, compresslevel=6, mtime=0)

    encode_times_ms: List[float] = []
    decode_times_ms: List[float] = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        encoded = encoder(records)
        t1 = time.perf_counter()
        decoder(encoded)
        t2 = time.perf_counter()
        encode_times_ms.append((t1 - t0) * 1000.0)
        decode_times_ms.append((t2 - t1) * 1000.0)

    return (
        name,
        len(raw_bytes),
        len(gzipped_bytes),
        statistics.median(encode_times_ms),
        statistics.median(decode_times_ms),
    )

def main() -> None:
    records = make_sample_records(count=1000)
    results = [
        measure_format("JSON", records, encode_json, decode_json),
        measure_format("CSV", records, encode_csv, decode_csv),
    ]
    header = f"{'Format':<8} {'Raw (B)':>12} {'Gzip (B)':>12} {'Encode ms':>12} {'Decode ms':>12}"
    print(header)
    print("-" * len(header))
    for name, raw_size, gz_size, enc_ms, dec_ms in results:
        print(f"{name:<8} {raw_size:>12} {gz_size:>12} {enc_ms:>12.3f} {dec_ms:>12.3f}")

if __name__ == "__main__":
    main()
