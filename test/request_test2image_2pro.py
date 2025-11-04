import requests

# 定义服务地址和路由（请确保服务器地址、端口和路由与实际情况一致）
url = "http://127.0.0.1:8001/text2image/text2image_2pro"

# 定义请求头
headers = {
    "Content-Type": "application/json",
}

# 定义请求体（与 text2image_2pro 接口的 ModelInput 保持一致）
data = {
    "user_id": 123,
    "prompt": "一间30平方米的卧室,图片中不能出现人物",
    "req_schedule_conf": "general_v20_9B_pe",
    "llm_seed": -1,
    "seed": -1,
    "scale": 3.7,
    "ddim_steps": 30,
    "width": 640,
    "height": 640,
    "use_pre_llm": False,
    "use_sr": False
}

# 发送 POST 请求
response = requests.post(url, headers=headers, json=data)

# 打印响应结果
if response.status_code == 200:
    print("请求成功！响应数据：")
    print(response.json())
else:
    print(f"请求失败！状态码：{response.status_code}")
    print("错误信息：", response.text)
