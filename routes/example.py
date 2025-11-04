"""
一个扩展路由的示例
1.定义输入输出数据模型
2.定义一个子路由
3.定义一个路由
4.配置文件的使用
5.日志的使用
"""
from fastapi import APIRouter, Depends, status
from app import verify_api_key
from pydantic import BaseModel
from core.core import load_config, get_logger
from typing import Optional
import asyncio

class InputExample(BaseModel):
    """
    输入数据模型，这里我的输入输出数据模型同一个
    """
    prompt: Optional[str] = None


# 定义一个子路由
router = APIRouter()

# 加载配置文件
config = load_config("./config/main_config.yml")
# 实例化一个日志
logger = get_logger(__name__,config["logger_file"])

# 定义一个路由
@router.get(
    "/return_prompt",
    response_model=InputExample,# 返回数据模型
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def return_prompt(request : InputExample):
    # 模拟io
    asyncio.sleep(1)
    # 使用配置文件
    config["example"]["prompt"]=request.prompt
    # 使用日志
    logger.info("this is a example")
    return InputExample(prompt=config["example"]["prompt"])