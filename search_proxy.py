#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TourismCast 本地预览代理
========================
为什么需要它：百度千帆 AI 搜索接口（qianfan.baidubce.com）不支持浏览器跨域（CORS），
网页里的「联网检索」无法直连，需要同源代理转发。

用法（在 网站原型 目录下）：
    python search_proxy.py          # 默认端口 8765
    python search_proxy.py 9000     # 指定端口

启动后访问 http://127.0.0.1:8765/index.html 即可，
网页中「联网检索」会自动走本代理的 /qianfan-search 路径转发到千帆。
API Key 由浏览器请求头 X-Qianfan-Key 携带，本脚本不保存任何密钥。
"""
import json
import os
import sys
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

QIANFAN_BASE = "https://qianfan.baidubce.com"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if not self.path.startswith("/qianfan-search"):
            self.send_error(404, "unknown proxy path")
            return
        target = QIANFAN_BASE + self.path[len("/qianfan-search"):]
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = self.rfile.read(length)
            key = self.headers.get("X-Qianfan-Key", "")
            req = urllib.request.Request(
                target,
                data=payload,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + key,
                },
            )
            with urllib.request.urlopen(req, timeout=30) as upstream:
                body = upstream.read()
                self.send_response(upstream.status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
        except urllib.error.HTTPError as e:
            body = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
        except Exception as e:
            body = json.dumps({"code": -1, "msg": "proxy error: %s" % e}).encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # 安静一点
        pass


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print("TourismCast 本地预览：http://127.0.0.1:%d/index.html" % PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
