import json
import os
import subprocess
from openai import OpenAI

# Khởi tạo client kết nối tới endpoint tương thích OpenAI cục bộ (vLLM, SGLang)
client = OpenAI(
    base_url=os.getenv("OPENAI_BASE_URL", "http://localhost:8000/v1"),
    api_key=os.getenv("OPENAI_API_KEY", "EMPTY"),
)

def run_system_command(command: str) -> str:
    """Rào chắn an toàn: Phê duyệt của con người và thực thi lệnh có timeout."""
    print(f"\n[CẢNH BÁO KIỂM DUYỆT] Agent yêu cầu thực thi: {command}")
    approval = input("Bạn có cho phép thực thi lệnh này không? (y/n): ").strip().lower()
    if approval != "y":
        return "Lỗi: Lệnh bị từ chối bởi người giám sát."

    try:
        # Bắt đầy đủ stdout và stderr, giới hạn thời gian chạy 60 giây
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        
        output_parts = []
        if result.stdout.strip():
            output_parts.append(f"STDOUT:\n{result.stdout.strip()}")
        if result.stderr.strip():
            output_parts.append(f"STDERR:\n{result.stderr.strip()}")
            
        execution_summary = "\n".join(output_parts)
        if not execution_summary:
            execution_summary = "Lệnh đã chạy xong, không có đầu ra văn bản."
            
        return f"Mã thoát: {result.returncode}\n{execution_summary}"
        
    except subprocess.TimeoutExpired:
        return "Lỗi: Quá trình thực thi vượt quá thời gian chờ (60s) và đã bị hủy bỏ."
    except Exception as e:
        return f"Lỗi ngoại lệ khi chạy lệnh: {str(e)}"

tools = [
    {
        "type": "function",
        "function": {
            "name": "run_system_command",
            "description": "Chạy một lệnh shell để kiểm tra mã nguồn hoặc chạy test suite.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Lệnh bash cần chạy, ví dụ: pytest tests/test_core.py",
                    }
                },
                "required": ["command"],
            },
        },
    }
]

def safe_tool_loop(prompt: str, max_iterations: int = 5):
    messages = [
        {
            "role": "system",
            "content": "Bạn là coding agent tự hành. Hãy dùng công cụ để kiểm tra mã trước khi đưa ra câu trả lời cuối.",
        },
        {"role": "user", "content": prompt},
    ]

    iteration = 0
    while iteration < max_iterations:
        iteration += 1
        print(f"\n--- Vòng lặp thứ {iteration}/{max_iterations} ---")

        response = client.chat.completions.create(
            model="Qwen/Qwen4-35B-A3B",
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )

        message = response.choices[0].message
        messages.append(message)

        # Nếu mô hình không gọi thêm công cụ nào, hoàn tất vòng lặp
        if not message.tool_calls:
            print("\nAgent đã hoàn tất tác vụ.")
            print(f"Kết quả cuối cùng:\n{message.content}")
            break

        # Xử lý tuần tự các lời gọi công cụ
        for tool_call in message.tool_calls:
            function_name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments)

            if function_name == "run_system_command":
                tool_result = run_system_command(arguments.get("command", ""))
            else:
                tool_result = "Lỗi: Công cụ yêu cầu không tồn tại trong hệ thống."

            # Nạp lại kết quả môi trường vào ngữ cảnh cho lượt suy luận kế tiếp
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": tool_result,
            })
    else:
        print("\nĐạt giới hạn vòng lặp tối đa. Buộc dừng để ngăn chặn tiêu tốn tài nguyên vô hạn.")

if __name__ == "__main__":
    safe_tool_loop("Hãy chạy bộ kiểm thử trong thư mục tests và phân tích lỗi nếu có.")
