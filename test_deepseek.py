import os
from dotenv import load_dotenv
from openai import OpenAI

# 自动读取当前目录的 .env
load_dotenv()

api_key = os.getenv("DEEPSEEK_API_KEY")
if not api_key or api_key == "在这里填入你的DeepSeek_API_Key":
    raise SystemExit("请先把 .env.example 复制为 .env，并填入真实 API Key。")

client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com",
)

response = client.chat.completions.create(
    model=os.getenv("DEEPSEEK_MODEL", "deepseek-flash"),
    messages=[
        {"role": "system", "content": "你是一个简洁的中文助手。"},
        {"role": "user", "content": "请用一句话介绍错峰定价。"},
    ],
    stream=False,
)

print("DeepSeek 调用成功：")
print(response.choices[0].message.content)
