#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TourismCast 本地预览代理
========================
为什么需要它：
1) 百度千帆 AI 搜索接口（qianfan.baidubce.com）不支持浏览器跨域（CORS），
   网页里的「联网检索」无法直连，需要同源代理转发。
2) WorkBuddy 云只对白名单来源（本地开发地址）放行，线上浏览器直连会 403。
   本地虽然白名单放行，但用代理可以完整模拟线上 Worker 的转发行为，
   验证「网页 -> 代理 -> 云端」整条链路。

代理路径（与线上 Cloudflare Worker 保持一致）：
- /qianfan-search/v2/ai_search/*  -> https://qianfan.baidubce.com/v2/ai_search/*
- /wb-proxy/.cloud/*              -> https://tourismcast.app.workbuddy.host/.cloud/*

用法（在 网站原型 目录下）：
    python search_proxy.py          # 默认端口 8765
    python search_proxy.py 9000     # 指定端口

启动后访问 http://127.0.0.1:8765/index.html 即可。
API Key 由浏览器请求头带入，本脚本不保存任何密钥；
转发到上游时去除浏览器 Origin，模拟线上 Worker 行为。
"""
import json
import os
import sys
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

QIANFAN_BASE = "https://qianfan.baidubce.com"
WB_BASE = "https://tourismcast.app.workbuddy.host"
WB_PREFIX = "/wb-proxy"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765

# 转发到上游时透传的头（不含 Origin/Referer，模拟线上 Worker）
PASSTHROUGH_HEADERS = [
    "content-type",
    "accept",
    "x-wb-webapp-access-key",
    "authorization",
    "x-conversation-id",
]


def _send_cors(handler, origin="*"):
    handler.send_header("Access-Control-Allow-Origin", origin)
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.send_header(
        "Access-Control-Allow-Headers",
        "Content-Type, Accept, Authorization, X-Qianfan-Key, "
        "x-wb-webapp-access-key, X-Conversation-ID",
    )
    handler.send_header("Access-Control-Expose-Headers", "X-Request-ID, X-Trace-Id")


class Handler(SimpleHTTPRequestHandler):
    def _handle_options(self):
        self.send_response(204)
        _send_cors(self, self.headers.get("Origin", "*"))
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def _proxy(self, target, use_qianfan_key=False):
        length = int(self.headers.get("Content-Length") or 0)
        payload = self.rfile.read(length) if length else None
        headers = {}
        for k in PASSTHROUGH_HEADERS:
            v = self.headers.get(k)
            if v:
                headers[k] = v
        if use_qianfan_key:
            key = self.headers.get("X-Qianfan-Key", "")
            if not key:
                body = json.dumps({"error": "missing_key"}).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                _send_cors(self, self.headers.get("Origin", "*"))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            headers["Authorization"] = "Bearer " + key
        req = urllib.request.Request(target, data=payload, method=self.command, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as upstream:
                body = upstream.read()
                status = upstream.status
                ctype = upstream.headers.get("Content-Type", "application/json")
        except urllib.error.HTTPError as e:
            body = e.read()
            status = e.code
            ctype = e.headers.get("Content-Type", "application/json; charset=utf-8")
        except Exception as e:
            body = json.dumps({"code": -1, "msg": "proxy error: %s" % e}).encode("utf-8")
            status = 502
            ctype = "application/json; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        _send_cors(self, self.headers.get("Origin", "*"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._handle_options()

    def do_GET(self):
        if self.path.startswith(WB_PREFIX + "/.cloud/"):
            target = WB_BASE + self.path[len(WB_PREFIX):]
            self._proxy(target)
            return
        super().do_GET()

    def do_POST(self):
        if self.path.startswith("/qianfan-search"):
            target = QIANFAN_BASE + self.path[len("/qianfan-search"):]
            self._proxy(target, use_qianfan_key=True)
            return
        if self.path.startswith(WB_PREFIX + "/.cloud/"):
            target = WB_BASE + self.path[len(WB_PREFIX):]
            self._proxy(target)
            return
        self.send_error(404, "unknown proxy path")

    def log_message(self, fmt, *args):  # 安静一点
        pass


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print("TourismCast 本地预览：http://127.0.0.1:%d/index.html" % PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
