import requests

# 定义服务地址和路由
url = "http://127.0.0.1:8001/text2image/text2image_2_1"

# 定义请求头
headers = {
    "Content-Type": "application/json",
}

# 定义请求体
data = {
    "user_id": 123,
    "prompt": "30平方米的卧室，科幻风空间",
    "image_num": 3,
    "req_schedule_conf": "general_v20_9B_pe",
    "llm_seed": -1,
    "seed": -1,
    "scale": 3.5,
    "ddim_steps": 25,
    "width": 512,
    "height": 512,
    "use_pre_llm": True,
    "use_sr": False,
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