/**
 * Ví dụ minh họa cơ chế lọc dữ liệu (Data Sanitization) 
 * Nhằm ngăn chặn rò rỉ metadata nhạy cảm sang SDK chống gian lận.
 */

const userSessionData = {
    userId: "user_vn_2027",
    sessionToken: "abc-123-xyz",
    // Tiêu đề chứa thông tin dự án nhạy cảm - CẦN LOẠI BỎ
    chatTitle: "Thiết kế hệ thống thanh toán cho ngân hàng nội địa", 
    // Tọa độ GPS chính xác - CẦN LOẠI BỎ
    location: { lat: 10.762622, lng: 106.660172, precision: "high" },
    deviceInfo: {
        ip: "14.161.x.x",
        userAgent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)..."
    }
};

/**
 * Hàm tạo đối tượng dữ liệu an toàn cho đối tác (như Sift)
 * Chỉ giữ lại các trường phục vụ mục đích chống gian lận.
 */
function filterDataForVendor(rawSession) {
    return {
        "$user_id": rawSession.userId,
        "$session_id": rawSession.sessionToken,
        "$ip": rawSession.deviceInfo.ip,
        // Chỉ gửi thông tin trình duyệt để định danh thiết bị
        "$browser": {
            "$user_agent": rawSession.deviceInfo.userAgent
        },
        // KHÔNG bao gồm chatTitle hay location chính xác.
        // Thay thế bằng mã quốc gia nếu thực sự cần dữ liệu địa lý.
        "$site_country": "VN" 
    };
}

const safePayload = filterDataForVendor(userSessionData);

// Sau khi lọc, payload mới chỉ chứa các thông tin định danh thiết bị cơ bản.
// vendorSDK.track("$login_attempt", safePayload);

console.log("Payload đã lọc an toàn:", JSON.stringify(safePayload, null, 2));
