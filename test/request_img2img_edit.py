import requests

url = "http://127.0.0.1:8001/img2img/img2img_edit"

headers = {
    "Content-Type": "application/json",
}

data = {
    "user_id": 123,
    "req_key": "byteedit_v2.0",
    "prompt": "把床换成沙发，其它物品不要改变",
    "scale": 0.5,
    "image_num": 1,
    "image_urls": ["https://big.justeasy.cn/large/202405/20240504115137_6635b0c90d287.jpg?imageslim"]
}

response = requests.post(url, headers=headers, json=data)

if response.status_code == 200:
    print("请求成功！响应数据：")
    print(response.json())
else:
    print(f"请求失败！状态码：{response.status_code}")
    print("错误信息：", response.text)
