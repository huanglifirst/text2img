"""
程序入口：
1.从app.py导入fastapi app
2.从routes中注册路由
3.启动api服务
"""
import uvicorn
import uvicorn
from core.core import load_config
from app import app
from routes import main_router

app.include_router(main_router)

if __name__ == "__main__":
    config = load_config("./config/main_config.yml")
    fastapi_config = config["fastapi"]

    print(f'Visit http://localhost:{fastapi_config["api_port"]}/docs to see the API documentation.')
    uvicorn.run(app, host=fastapi_config["api_host"], port=fastapi_config["api_port"])