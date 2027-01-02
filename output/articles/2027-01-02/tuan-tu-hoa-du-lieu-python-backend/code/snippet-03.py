import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Tuple

ALLOWED_KEYS: FrozenSet[str] = frozenset({"order_id", "customer", "amount_vnd", "paid"})
MAX_AMOUNT_VND = 1_000_000_000
MAX_PAYLOAD_BYTES = 16 * 1024  # 16 KiB cho một bản ghi đơn hàng đơn lẻ

class PayloadValidationError(ValueError):
    """Ngoại lệ khi dữ liệu không đạt hợp đồng schema hoặc giới hạn an toàn."""

@dataclass(frozen=True)
class OrderPayload:
    order_id: str
    customer: str
    amount_vnd: int
    paid: bool

def _reject_duplicate_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    obj: Dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise PayloadValidationError(f"Duplicate JSON key detected: {key}")
        obj[key] = value
    return obj

def _is_strict_int(value: Any) -> bool:
    # Trong Python, bool là lớp con của int nên phải loại trừ rõ ràng
    return isinstance(value, int) and not isinstance(value, bool)

def parse_and_validate_order(raw_bytes: bytes) -> OrderPayload:
    if len(raw_bytes) > MAX_PAYLOAD_BYTES:
        raise PayloadValidationError(
            f"Payload exceeds maximum size of {MAX_PAYLOAD_BYTES} bytes"
        )
    try:
        text = raw_bytes.decode("utf-8")
        data = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise PayloadValidationError(f"Invalid or unsafe UTF-8 JSON payload: {exc}") from exc

    if not isinstance(data, dict):
        raise PayloadValidationError("Root JSON value must be an object")

    incoming_keys = frozenset(data.keys())
    unknown_keys = incoming_keys - ALLOWED_KEYS
    missing_keys = ALLOWED_KEYS - incoming_keys
    if unknown_keys:
        raise PayloadValidationError(f"Unexpected keys: {sorted(unknown_keys)}")
    if missing_keys:
        raise PayloadValidationError(f"Missing required keys: {sorted(missing_keys)}")

    order_id = data["order_id"]
    customer = data["customer"]
    amount_vnd = data["amount_vnd"]
    paid = data["paid"]

    if not isinstance(order_id, str) or not order_id.startswith("ORD-") or len(order_id) > 32:
        raise PayloadValidationError("Invalid order_id format")
    if not isinstance(customer, str) or not (1 <= len(customer.strip()) <= 120):
        raise PayloadValidationError("Invalid customer name")
    if not _is_strict_int(amount_vnd) or not (0 < amount_vnd <= MAX_AMOUNT_VND):
        raise PayloadValidationError("amount_vnd must be a positive integer within limit")
    if not isinstance(paid, bool):
        raise PayloadValidationError("paid must be a boolean")

    return OrderPayload(
        order_id=order_id,
        customer=customer.strip(),
        amount_vnd=amount_vnd,
        paid=paid,
    )

def sign_envelope(payload: bytes, secret_key: bytes) -> bytes:
    """Ký HMAC-SHA256 đặt trước phần thân byte."""
    if len(secret_key) < 32:
        raise ValueError("Secret key must be at least 32 bytes")
    mac = hmac.new(secret_key, payload, hashlib.sha256).digest()
    return mac + payload

def verify_envelope(envelope: bytes, secret_key: bytes) -> bytes:
    """Xác minh chữ ký theo thời gian hằng trước khi giải tuần tự hóa."""
    digest_size = hashlib.sha256().digest_size
    if len(envelope) <= digest_size:
        raise PayloadValidationError("Envelope is too short")
    received_mac = envelope[:digest_size]
    payload = envelope[digest_size:]
    expected_mac = hmac.new(secret_key, payload, hashlib.sha256).digest()
    if not hmac.compare_digest(received_mac, expected_mac):
        raise PayloadValidationError("Integrity check failed: invalid HMAC signature")
    return payload
