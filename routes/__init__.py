"""
路由模块

1. 通过 FastAPI 的 APIRouter 创建路由模块
2.注册一个获取当前所有功能，说明的路由
3. 将路由模块注册到主路由模块中
"""

from typing import Dict

from fastapi import Depends, status, APIRouter
from pydantic import BaseModel

from app import verify_api_key


class ModelList(BaseModel):
    function_list: Dict


mode_list = {
    "/img2img": "集合火山通用文生图2.1功能，文档地址：https://www.volcengine.com/docs/6791/1366783",
    "/image2image/edit": "集合火山通用2.0Pro-指令编辑功能，文档地址：https://www.volcengine.com/docs/6791/1384311",
    "/text2image": "统一文生图接口，自动路由到 SD2.1 或 ComfyUI"
}

main_router = APIRouter()


@main_router.get(
    "/model_list",
    response_model=ModelList,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def model_list():
    """获取当前支持的所有功能模型"""
    return ModelList(function_list=mode_list)


# ——— 统一 /text2image 接口 ———
from routes.text2image import router as text2image_router
main_router.include_router(text2image_router, prefix="/text2image", tags=["统一文生图"])

from routes.img2img import router as img2img_router
main_router.include_router(img2img_router, prefix="", tags=["图生图"])

from routes.img2img_edit import router as img2img_edit_router
main_router.include_router(img2img_edit_router, prefix="/img2img", tags=["图编辑"])

from routes.tools import router as tools_router
main_router.include_router(tools_router, prefix="/tools", tags=["常用工具"])

from routes.style_square import router as style_square_router
main_router.include_router(style_square_router, prefix="/style_square", tags=["风格广场"])

