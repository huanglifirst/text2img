"""
一个扩展路由的示例
1.定义输入输出数据模型
2.定义一个子路由
3.定义一个路由
4.配置文件的使用
5.日志的使用
"""

from fastapi import APIRouter, Depends, status, Form, Request
from app import verify_api_key
from pydantic import BaseModel,Field
from core.core import load_config, get_logger,save_base64_image,get_image_wh,imgurl_to_base64, submit_task, async_range,submit_task_async,submit_multi_task
from core.database import HuaWeiObs
from typing import Optional, Any, List
import asyncio
from volcengine.visual.VisualService import VisualService
from datetime import datetime
import os 
import json
import re
import time

class ModelOutput(BaseModel):
    """
    输出数据模型
    """
    status: int
    msg: str = ""
    image_urls: Any = None
    list: Any = None

# 定义一个子路由
router = APIRouter()

# 加载配置文件
config = load_config("./config/main_config.yml")
# 实例化一个日志
logger = get_logger(__name__,config["logger_file"])

# 定义一个路由
@router.post(
    "/img2img",
    response_model=ModelOutput,# 返回数据模型
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def img2img(
    request_old : Request,
    # 图生图类型（ 1：canny / 轮廓边缘 （图生图   线搞图生图）2：  depth/景深  （彩平图生图） ）
    img_type: Optional[int] = Form(1),
    # 图片类型 强度/匹配权重  type_strength => args (0.0,1.0]
    type_strength: Optional[float] = Form(0.6),
    # 图片Url  img_urls => image_urls  必
    img_urls: Optional[List[str]] = Form(default=[]),
    # 图片_base64
    img_base64s: Optional[List[str]] = Form(default=[]),
    # 图片描述  img_prompt => prompt
    img_prompt: Optional[str] = Form(""),
    # 文本描述强度  prompt_strength => scale [1.0,30.0]
    prompt_strength: Optional[float] = Form(7.0),
    # 选择风格/算法（1：通用  2：质感  3：二次元） img_prompt => req_key [1, 3]
    img_style: Optional[int] = Form(1),
    # 风格id
    style_id: Optional[int] = Form(1),
    # 风格强度 [0.0, 1.0]
    style_strength: Optional[float] = Form(0.0),
    # 结果图片宽
    img_width: Optional[int] = Form(1024),
    # 结果图片高
    img_height: Optional[int] = Form(1024),
    # 图片张数[1,2]
    img_num: Optional[int] = Form(1),
    ):
    """
    图生图_通用
    """
    # 获取当前时间
    now = datetime.now()
    now_formatted_time = now.strftime("%Y-%m-%d-%H-%M-%S")
    logger.info(f'{now_formatted_time}')

    request_new = {}

    content_type = request_old.headers.get("Content-Type", "")
    if "application/json" in content_type:
        try:
            json_body = await request_old.json()
            request_new = json_body
        except Exception as e:
            return ModelOutput(status=-200, msg=f"JSON 解析错误: {str(e)}")
    else:
        request_new = {
            "img_urls": img_urls,
            "img_base64s":img_base64s,
            "img_width": img_width,
            "img_height": img_height,
            "img_num": img_num,
            "img_prompt": img_prompt,
            "prompt_strength": prompt_strength,
            "img_type": img_type,
            "type_strength": type_strength,
            "img_style": img_style,
            "style_id": style_id,
            "style_strength": style_strength,
        }

    # 图生图json
    yml_config = {}

    # ****参数检查****
    # 验证 图片类型是否有效
    img_type_j = request_new["img_type"]
    if not (type(img_type_j) is int) or img_type_j < 1 or img_type_j > 4:
        return ModelOutput(status=-200,msg="参数错误: 图片类型/img_type")
    if img_type_j == 1 or img_type_j == 2 :
        # 图片风格/算法验证
        img_style_j = request_new["img_style"]
        if not (type(img_style_j) is int) or img_style_j < 1 or  img_style_j > 3:
            return ModelOutput(status=-200, msg="参数错误: 风格/img_style")
        if img_style_j == 1:
            # 读取图生图通用_通用2.0Pro 字典
            yml_config = {**config['img2img_ty'], **config['img2img_gg']}
        elif img_style_j == 2:
            # 读取图生图_通用XL Pro 字典
            yml_config = {**config['img2img_xl'], **config['img2img_gg']}
        else:
            # 读取图生图_动漫1.3X 字典
            yml_config = {**config['img2img_dm'], **config['img2img_gg']}
            
            # 验证 图片类型是否有效
            # 默认值：1024，取值范围为[576,1728]
            img_width_j = request_new["img_width"]
            img_height_j = request_new["img_height"]
            if not (type(img_width_j) is int) or img_width_j <= 0 or img_width_j > 1728:
                return ModelOutput(status=-200,msg="参数错误: 图片宽/img_width")
            if not (type(img_height_j) is int)  or img_height_j <= 0 or img_height_j > 1728:
                return ModelOutput(status=-200,msg="参数错误: 图片高/img_height")
            if 'width' in yml_config:
                yml_config['width'] = img_width_j
            if 'height' in yml_config:
                yml_config['height'] = img_height_j

        # 图片类型匹配权重验证 (0.0, 1.0]
        type_strength_j = request_new["type_strength"]
        if not (type(type_strength_j) is float) or type_strength_j <= 0.0 or type_strength_j > 1.0:
            return ModelOutput(status=-200,msg="参数错误: 匹配权重/type_strength")
        controlnet_args = yml_config.get("controlnet_args", [])
        if controlnet_args:
            for arg in controlnet_args:
                arg["strength"] = type_strength_j
                if img_type_j == 1:
                    arg["type"] = "canny"
                else:
                    arg["type"] = "depth"
        if 'strength' in yml_config:
            yml_config['strength'] = type_strength_j
    # 验证 图片的URL是否有效
    img_urls_j = request_new["img_urls"]
    url_pattern = r'^(https?|ftp)://[^\s/$.?#].[^\s]*$'
    img_urls_b = True
    if  type(img_urls_j) is list and len(img_urls_j) > 0:
        for i in img_urls_j:
            if not re.match(url_pattern, i):
                img_urls_b = False
                break
    else:
        img_urls_b = False
    # 验证 图片base64是否有效
    img_base64s_j = request_new["img_base64s"]
    img_base64s_b = True
    if type(img_base64s_j) is list and len(img_base64s_j) > 0:
        for i in img_base64s_j:
            if i == "":
                img_base64s_b = False
                break
    else:
        img_base64s_b = False
    # 验证 图片URL 与 base64 是否有效
    if not img_urls_b and not img_base64s_b:
        return ModelOutput(status=-200, msg=f"参数错误: 图片 URL/img_urls 或 URL/img_base64s") 
    if img_urls_b and 'image_urls' in yml_config:
        yml_config['image_urls'] = img_urls_j
        del yml_config['binary_data_base64']
    else:
        if img_base64s_b and 'binary_data_base64' in yml_config:
            yml_config['binary_data_base64'] = img_base64s_j
            del yml_config['image_urls']
    
    # 图片描述验证
    img_prompt_j = request_new["img_prompt"]
    if img_prompt_j == "":
        return ModelOutput(status=-200, msg="参数错误: 图片描述/img_prompt")
    if 'prompt' in yml_config:
        yml_config['prompt'] = img_prompt_j
    if 'custom_prompt' in yml_config:
        yml_config['custom_prompt'] = img_prompt_j
    
    # 文本强度验证[1, 30]
    prompt_strength_j = request_new["prompt_strength"]
    if not ((type(prompt_strength_j) is float) or (type(prompt_strength_j) is int)) or prompt_strength_j < 1.0 or prompt_strength_j > 30.0:
        return ModelOutput(status=-200,msg="参数错误: 文本强度/prompt_strength")
    if 'scale' in yml_config:
        yml_config['scale'] = prompt_strength_j

    # 实例化一个服务
    visual_service = VisualService()
    visual_service.set_ak(config["ak"])
    visual_service.set_sk(config["sk"])

    # 生成图片
    multi_task_result = await submit_multi_task(
        visual_service,
        yml_config,
        obs_cfg=config['OBS'],
        image_num=request_new["img_num"],
        poll_num=config['poll_num'],
        poll_time=config['poll_time'],
        image_format='png'
    )

    return ModelOutput(**multi_task_result)
