import asyncio
from chatterbot import ChatBot
from chatterbot.logic import BestMatch
import ollama

class HybridBot:
    def __init__(self):
        self.chatterbot = ChatBot(
            'HybridBot',
            storage_adapter='chatterbot.storage.SQLStorageAdapter',
            database_uri='sqlite:///db.sqlite3',
            logic_adapters=[{
                'import_path': 'chatterbot.logic.BestMatch',
                'maximum_similarity_threshold': 0.7
            }]
        )

    async def get_response(self, user_input):
        loop = asyncio.get_event_loop()
        # Chạy tác vụ I/O trong executor để không chặn luồng chính
        response = await loop.run_in_executor(None, self.chatterbot.get_response, user_input)
        
        if response.confidence > 0.7:
            return str(response)
        
        # Gọi Ollama khi độ tin cậy thấp
        try:
            llm_response = ollama.chat(model='llama3', messages=[
                {'role': 'user', 'content': user_input}
            ])
            return llm_response['message']['content']
        except Exception:
            return "Xin lỗi, tôi chưa có câu trả lời phù hợp."
