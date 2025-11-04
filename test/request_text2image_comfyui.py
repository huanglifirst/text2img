#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
示例脚本：调用 /text2image/text2image_comfyui 接口
-----------------------------------------------
重点改动：
1. 删除 loraname 字段
2. 新增 style_id 字段，用于后端查询 LoRA 风格并自动拼接到 prompt
"""

import json
import requests

# 1) 服务地址
url = "http://127.0.0.1:8001/text2image/text2image_comfyui"

# 2) 请求头 – 若后端启用了 api_key，请在此追加
headers = {
    "Content-Type": "application/json",
    # "Authorization": "Bearer <你的 api_key>",
}

# 3) 请求体
data = {
    "user_id": 123,
    "prompt": "60平方米的客厅",
    "basestyle": 3,            # 1: SD1.5 · 2: SDXL · 3: 二次元
    "ptype": 2,                # 图片高度类型：1→512px，2→768px，3→1024px
    "picpercent": "16:9",       # 宽高比：1:1、3:2、2:3、4:3、3:4、16:9
    "image_num": 3,            # 同时生成几张
    "steps": 20,               # 采样步数
    "cfg_scale": 7.5,          # 引导强度（CFG scale）
    "style_id": 13,           # LoRA 风格 ID（数据库 ai_style 表中的 id）

    # 以下可选：
    # "stylestrength": 0.8,
    # "cnweight": 1.0,
    # "uid": "tester_001",
}

# 4) 发送请求
resp = requests.post(url, headers=headers, json=data)

# 5) 打印结果
if resp.status_code == 200:
    print("✅ 请求成功，返回 JSON：")
    print(json.dumps(resp.json(), ensure_ascii=False, indent=2))
else:
    print(f"❌ 请求失败：{resp.status_code}")
    print(resp.text)
