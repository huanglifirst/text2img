import requests

# 定义服务地址和路由
url = "http://127.0.0.1:8001/img2img"

# 定义请求头
headers = {
    "Content-Type": "application/json",
}

# 定义请求体
data = {
    "user_id": 123456,
    "image_urls": "https://aiimg.justeasy.cn/ai/202503/201220_67e540a43ff2a.jpg",
    "req_key": 0,
    "prompt": "大师",
    "scale": 3.5,
    "args":0.7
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