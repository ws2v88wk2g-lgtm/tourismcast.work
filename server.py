"""
TourismCast 联网检索编排后端

作用：作为「OpenAI 兼容 /chat/completions」的中间层，让纯前端页面获得联网搜索能力。
- 前端请求若携带 search:true（放在 body 或 X-Search header），后端先调百度 AI 搜索，
  把检索摘要拼进 system prompt，再转发给 DeepSeek 并流式回传。
- 请求若无联网标记，则原样转发（透传），不产生搜索费用。

依赖：fastapi, uvicorn, httpx, python-dotenv, openai（见 requirements.txt）
启动：uvicorn server:app --reload --port 8000
"""

import os
import json
import httpx
from typing import Optional
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="TourismCast Search Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- 配置 ----
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE = os.getenv("DEEPSEEK_BASE", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

# 百度 AI 搜索（千帆）配置
BAIDU_API_KEY = os.getenv("BAIDU_API_KEY", "")
BAIDU_SECRET_KEY = os.getenv("BAIDU_SECRET_KEY", "")
BAIDU_SEARCH_URL = os.getenv(
    "BAIDU_SEARCH_URL",
    "https://qianfan.baidubce.com/v2/ai_search/web_search",
)

# 检索参数（可调）
SEARCH_RESULT_LIMIT = int(os.getenv("SEARCH_RESULT_LIMIT", "5"))
SEARCH_TIMEOUT = float(os.getenv("SEARCH_TIMEOUT", "15"))


# ---- 百度 AI 搜索：获取 access_token ----
_token_cache = {"token": None, "expires": 0}


async def baidu_access_token() -> str:
    import time
    if _token_cache["token"] and _token_cache["expires"] > time.time() + 60:
        return _token_cache["token"]
    url = "https://aip.baidubce.com/oauth/2.0/token"
    params = {
        "grant_type": "client_credentials",
        "client_id": BAIDU_API_KEY,
        "client_secret": BAIDU_SECRET_KEY,
    }
    async with httpx.AsyncClient(timeout=SEARCH_TIMEOUT) as client:
        r = await client.post(url, params=params)
        r.raise_for_status()
        data = r.json()
    token = data.get("access_token", "")
    _token_cache["token"] = token
    _token_cache["expires"] = time.time() + int(data.get("expires_in", 2592000)) - 60
    return token


async def baidu_search(query: str) -> list:
    """调用百度 AI 搜索，返回 [{title, url, snippet}] 列表。失败时返回空列表（降级）。"""
    if not BAIDU_API_KEY or not BAIDU_SECRET_KEY:
        print("[search] 未配置百度 API Key，跳过检索")
        return []
    try:
        token = await baidu_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messages": [{"role": "user", "content": query}],
            "resource": {"ai_search": {"web_search": True}},
        }
        async with httpx.AsyncClient(timeout=SEARCH_TIMEOUT) as client:
            r = await client.post(BAIDU_SEARCH_URL, headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
        results = []
        # 兼容不同返回结构：尝试多种可能字段
        refs = (
            data.get("references")
            or data.get("search_results")
            or data.get("data", {}).get("references")
            or []
        )
        for item in refs[:SEARCH_RESULT_LIMIT]:
            results.append(
                {
                    "title": item.get("title", "") or item.get("name", ""),
                    "url": item.get("url", "") or item.get("link", ""),
                    "snippet": item.get("content", "")
                    or item.get("summary", "")
                    or item.get("snippet", ""),
                }
            )
        return [x for x in results if x["snippet"] or x["title"]]
    except Exception as e:  # 检索失败不阻断主流程
        print(f"[search] 百度检索失败，降级为无检索：{e}")
        return []


def build_search_context(query: str, results: list) -> str:
    if not results:
        return ""
    lines = [
        f"以下是针对「{query}」实时联网检索到的信息（截至当前，仅供核验参考，不得视为既成事实）：",
    ]
    for i, r in enumerate(results, 1):
        title = r["title"] or "（无标题）"
        url = r["url"] or ""
        snippet = (r["snippet"] or "").strip()
        lines.append(f"[{i}] {title}\n    {snippet}" + (f"\n    来源：{url}" if url else ""))
    return "\n".join(lines) + "\n\n检索信息仅作判断依据，请结合历史数据综合判断，并明确标注不确定性与时效。\n"


@app.get("/")
def root():
    return {"ok": True, "service": "TourismCast Search Backend"}


@app.post("/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()

    search_flag = False
    search_query = ""
    # 1) body 扩展字段
    if body.get("search") is True:
        search_flag = True
        search_query = body.get("search_query") or body.get("query") or ""
    # 2) 自定义 header（前端透传）
    if request.headers.get("x-search") == "true":
        search_flag = True
        search_query = search_query or request.headers.get("x-search-query", "")

    messages = body.get("messages", [])

    # 联网检索：把摘要注入到 system 消息
    if search_flag and search_query:
        results = await baidu_search(search_query)
        ctx = build_search_context(search_query, results)
        if ctx:
            if messages and messages[0].get("role") == "system":
                messages = [dict(messages[0])] + list(messages[1:])
                messages[0]["content"] = (
                    messages[0]["content"] + "\n\n" + ctx
                )
            else:
                messages = [{"role": "system", "content": ctx}] + messages

    # 构造转发请求（透传 OpenAI 兼容字段）
    forward = {
        "model": body.get("model", DEEPSEEK_MODEL),
        "messages": messages,
        "temperature": body.get("temperature", 0.3),
        "stream": True,
    }
    # 保留 response_format 等可选字段
    for k in ("response_format", "max_tokens", "top_p"):
        if k in body:
            forward[k] = body[k]

    async def gen():
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream(
                    "POST",
                    f"{DEEPSEEK_BASE}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json=forward,
                ) as stream:
                    async for line in stream.aiter_lines():
                        if not line:
                            continue
                        if line.startswith("data:"):
                            yield line + "\n\n"
                        else:
                            yield line + "\n"
        except Exception as e:
            err = {
                "error": {
                    "message": f"backend_stream_error: {e}",
                    "type": "backend_error",
                }
            }
            yield f"data: {json.dumps(err)}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
