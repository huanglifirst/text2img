"""
    * Notes: comfyui 图片工具
    * User: cjs
    * Time: 2025/05/07
"""

from fastapi import APIRouter, Depends, status, Form, Request
from app import verify_api_key
from pydantic import BaseModel
from core.core import load_config, get_logger, submit_multi_task

from core.database import HuaWeiObs

from core.function_core import is_webimg_effective, is_base64img_effective
from typing import Optional, Any, List
import asyncio

from volcengine import visual
from volcengine.visual.VisualService import VisualService

from datetime import datetime
import os
import json
import ast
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


# 加载配置文件
config = load_config("./config/main_config.yml")
# 实例化一个日志
logger = get_logger(__name__, config["logger_file"])

# 定义一个子路由
router = APIRouter()

# *****************************************************************************
"""
    Notes: comfyui 图片超分辨率路由
    User: cjs
    Time: 2025/05/07
"""


@router.post(
    "/imgsuper",
    response_model=ModelOutput,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
# 图片超分辨率路由方法
async def imgsuper(
        request_old: Request,
        # 图片Url:  img_urls => image_urls
        img_urls: Optional[List[str]] = Form(default=[]),
        # 图片Base64: img_base64s => binary_data_base64
        img_base64s: Optional[List[str]] = Form(default=[]),
        # 图片质量: img_quality => model_quality  (1: LQ 2: MQ  3: HQ)
        img_quality: Optional[int] = Form(default=2),
):
    """
        Notes: comfyui 图片超分辨率路由方法
        User: cjs
        Time: 2025/05/07
    """

    # 获取当前时间
    # now_formatted_time = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")

    # 初始化参数
    request_new = {}

    # 初始化错误信息
    msg = ""

    # 获取用户token
    user_token = request_old.headers.get("token", "")
    if user_token == "":
        return ModelOutput(status=-200, msg=f"用户Token不能为空")

    # 获取用户数据  后补

    # 获取参数类型
    request_type = request_old.headers.get("Content-Type", "")
    if "application/json" in request_type:
        try:
            json_body = await request_old.json()
            request_new = json_body
        except Exception as e:
            msg = "参数错误: 解析失败"
            logger.exception(f'{msg}: {str(e)}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    else:
        request_new = {
            "img_urls": img_urls,
            "img_base64s": img_base64s,
            "img_quality": img_quality
        }

    # 图片参数字典
    yml_config = {**config['imgtool_super'], **config['imgtool_share']}

    # 图片限制大小字节
    img_size_restrict = [0, 5 * 1024 * 1024]

    # 图片限制宽
    img_width_restrict = [256, 1024]

    # 图片限制高
    img_height_restrict = [256, 1024]

    # 图片URL
    img_urls_j = request_new["img_urls"]

    # 图片base64
    img_base64s_j = request_new["img_base64s"]

    # 验证 图片是否有效
    if type(img_urls_j) is list and len(img_urls_j) > 0:
        imgurl_json = is_webimg_effective(img_urls_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['image_urls'] = img_urls_j
            del yml_config['binary_data_base64']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    elif type(img_base64s_j) is list and len(img_base64s_j) > 0:
        imgurl_json = is_base64img_effective(img_base64s_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['binary_data_base64'] = img_base64s_j
            del yml_config['image_urls']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    else:
        msg = '图片无效: 图片URL或图片base64不能同时为空'
        logger.exception(f'{msg}  \n  {request_new}')
        return ModelOutput(status=-200, msg='图片无效: 图片URL或图片base64不能同时为空')

    # 图片质量类型
    quality = {
        1: 'LQ',
        2: 'MQ',
        3: 'HQ'
    }
    quality_str = quality.get(request_new["img_quality"])
    yml_config['model_quality'] = quality_str

    # 初始化comfyui 请求
    visual_service = VisualService()
    visual_service.set_ak(config['ak'])
    visual_service.set_sk(config['sk'])
    try:
        # comfyui 同步请求 此功能不支持异步请求
        resp_json = visual_service.cv_process(yml_config)

        # comfyui 异步请求
        # resp = visual_service.cv_submit_task( yml_config)
        # comfyui 异步查询任务
        # resp = visual_service.cv_get_result(yml_config)

        # 解析响应结果 status
        if 'code' in resp_json:
            if resp_json['code'] == 10000 and 'data' in resp_json:
                image_urls = resp_json.get("data", {}).get("image_urls", [])
                if len(image_urls) > 0:
                    upload_rsp = HuaWeiObs(config['OBS']).upload_img_url(image_urls[0])
                    if upload_rsp.get("status") == 200:
                        img_url_obj = upload_rsp['url']
                        logger.info(f'成功：\n  {image_urls}  \n  {request_new}  \n  {resp_json}')
                        return ModelOutput(status=200, msg="成功", image_urls=[img_url_obj], list=resp_json)
                    else:
                        msg = f"任务结果获取失败：{upload_rsp['msg']}"
                        return ModelOutput(status=-200, msg=msg, image_urls=[image_urls], list=resp_json)
                else:
                    return ModelOutput(status=-200, msg="任务创建失败: 没有拿到结果图片", image_urls=image_urls,
                                       list=resp_json)
            else:
                # {resp_json['message']}
                msg = f"任务结果获取失败：{resp_json['message']}"
                logger.exception(f'{msg}  \n  {request_new}')
                return ModelOutput(status=-200, msg=msg)
        else:
            msg = f"任务结果获取失败：响应异常"
            logger.exception(f'{msg}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    except Exception as e:
        msg = str(e)
        # 转换成json
        exception_str = ast.literal_eval(str(e)).decode('utf-8')
        exception_json = json.loads(exception_str)

        # 判断是否是有效的
        if 'message' in exception_json:
            msg = f"任务创建失败：{exception_json['message']}"

        logger.exception(f'{msg}  {e}  \n  {request_new}')
        return ModelOutput(status=-200, msg=msg)


# *****************************************************************************
"""
    Notes: comfyui 图片图像增强路由
    User: cjs
    Time: 2025/05/07
"""


@router.post(
    "/imgenhance",
    response_model=ModelOutput,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
# 图片图像增强路由方法
async def imgenhance(
        request_old: Request,
        # 图片Url:  img_urls => image_urls
        img_urls: Optional[List[str]] = Form(default=[]),
        # 图片Base64: img_base64s => binary_data_base64
        img_base64s: Optional[List[str]] = Form(default=[]),
        # 图片质量: : img_quality => jpg_quality  [0, 100]
        img_quality: Optional[int] = Form(default=95),
):
    """
    
        Notes: comfyui 图片图像增强路由方法
        User: cjs
        Time: 2025/05/07
    """

    # 获取当前时间
    # now_formatted_time = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")

    # 初始化参数
    request_new = {}

    # 初始化错误信息
    msg = ""

    # 获取用户token
    user_token = request_old.headers.get("token", "")
    if user_token == "":
        return ModelOutput(status=-200, msg=f"用户Token不能为空")

    # 获取用户数据  后补

    # 获取参数类型
    request_type = request_old.headers.get("Content-Type", "")
    if "application/json" in request_type:
        try:
            json_body = await request_old.json()
            request_new = json_body
        except Exception as e:
            msg = "参数错误: 解析失败"
            logger.exception(f'{msg}: {str(e)}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    else:
        request_new = {
            "img_urls": img_urls,
            "img_base64s": img_base64s,
            "img_quality": img_quality
        }

    # 图片参数字典
    yml_config = {**config['imgtool_enhance'], **config['imgtool_share']}

    # 图片限制大小字节
    img_size_restrict = [0, 5 * 1024 * 1024]

    # 图片限制宽
    img_width_restrict = [50, 2128]

    # 图片限制高
    img_height_restrict = [50, 4046]

    # 图片URL
    img_urls_j = request_new["img_urls"]

    # 图片base64
    img_base64s_j = request_new["img_base64s"]

    # 验证 图片是否有效
    if type(img_urls_j) is list and len(img_urls_j) > 0:
        imgurl_json = is_webimg_effective(img_urls_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['image_urls'] = img_urls_j
            del yml_config['binary_data_base64']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    elif type(img_base64s_j) is list and len(img_base64s_j) > 0:
        imgurl_json = is_base64img_effective(img_base64s_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['binary_data_base64'] = img_base64s_j
            del yml_config['image_urls']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    else:
        msg = '图片无效: 图片URL或图片base64不能同时为空'
        logger.exception(f'{msg}  \n  {request_new}')
        return ModelOutput(status=-200, msg='图片无效: 图片URL或图片base64不能同时为空')

    # 图片质量
    yml_config['jpg_quality'] = request_new["img_quality"]

    print("____________________________________________")
    print(yml_config)
    print("____________________________________________")
    # 初始化comfyui 请求
    visual_service = VisualService()
    visual_service.set_ak(config['ak'])
    visual_service.set_sk(config['sk'])
    try:
        # comfyui 同步请求 此功能不支持异步请求
        resp_json = visual_service.cv_process(yml_config)

        # comfyui 异步请求
        # resp = visual_service.cv_submit_task( yml_config)
        # comfyui 异步查询任务
        # resp = visual_service.cv_get_result(yml_config)

        # 解析响应结果 status
        if 'code' in resp_json:
            if resp_json['code'] == 10000 and 'data' in resp_json:
                image_urls = resp_json.get("data", {}).get("image_urls", [])
                if len(image_urls) > 0:
                    upload_rsp = HuaWeiObs(config['OBS']).upload_img_url(image_urls[0])
                    if upload_rsp.get("status") == 200:
                        img_url_obj = upload_rsp['url']
                        logger.info(f'成功：\n  {image_urls}  \n  {request_new}  \n  {resp_json}')
                        return ModelOutput(status=200, msg="成功", image_urls=[img_url_obj], list=resp_json)
                    else:
                        msg = f"任务结果获取失败：{upload_rsp['msg']}"
                        return ModelOutput(status=-200, msg=msg, image_urls=[image_urls], list=resp_json)
                else:
                    return ModelOutput(status=-200, msg="任务创建失败: 没有拿到结果图片", image_urls=image_urls,
                                       list=resp_json)
            else:
                # {resp_json['message']}
                msg = f"任务结果获取失败：{resp_json['message']}"
                logger.exception(f'{msg}  \n  {request_new}')
                return ModelOutput(status=-200, msg=msg)
        else:
            msg = f"任务结果获取失败：响应异常"
            logger.exception(f'{msg}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    except Exception as e:
        msg = str(e)
        # 转换成json
        exception_str = ast.literal_eval(str(e)).decode('utf-8')
        exception_json = json.loads(exception_str)

        # 判断是否是有效的
        if 'message' in exception_json:
            msg = f"任务创建失败：{exception_json['message']}"

        logger.exception(f'{msg}  {e}  \n  {request_new}')
        return ModelOutput(status=-200, msg=msg)


# *****************************************************************************
"""
    Notes: comfyui 图片主体分割路由
    User: cjs
    Time: 2025/05/07
"""


@router.post(
    "/imgmaincut",
    response_model=ModelOutput,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
# 图片主体分割方法
async def imgmaincut(
        request_old: Request,
        # 图片Url:  img_urls => image_urls
        img_urls: Optional[List[str]] = Form(default=[]),
        # 图片Base64: img_base64s => binary_data_base64
        img_base64s: Optional[List[str]] = Form(default=[])
):
    """
    
        Notes: comfyui 图片主体分割方法
        User: cjs
        Time: 2025/05/07
    """

    # 获取当前时间
    # now_formatted_time = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")

    # 初始化参数
    request_new = {}

    # 初始化错误信息
    msg = ""

    # 获取用户token
    user_token = request_old.headers.get("token", "")
    if user_token == "":
        return ModelOutput(status=-200, msg=f"用户Token不能为空")

    # 获取用户数据  后补

    # 获取参数类型
    request_type = request_old.headers.get("Content-Type", "")
    if "application/json" in request_type:
        try:
            json_body = await request_old.json()
            request_new = json_body
        except Exception as e:
            msg = "参数错误: 解析失败"
            logger.exception(f'{msg}: {str(e)}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    else:
        request_new = {
            "img_urls": img_urls,
            "img_base64s": img_base64s
        }

    # 图片参数字典
    yml_config = {**config['imgtool_maincut'], **config['imgtool_share']}

    # 图片限制大小字节
    img_size_restrict = [0, 5 * 1024 * 1024]

    # 图片限制宽
    img_width_restrict = [128, 4096]

    # 图片限制高
    img_height_restrict = [128, 4096]

    # 图片URL
    img_urls_j = request_new["img_urls"]

    # 图片base64
    img_base64s_j = request_new["img_base64s"]

    # 验证 图片是否有效
    if type(img_urls_j) is list and len(img_urls_j) > 0:
        imgurl_json = is_webimg_effective(img_urls_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['image_urls'] = img_urls_j
            del yml_config['binary_data_base64']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    elif type(img_base64s_j) is list and len(img_base64s_j) > 0:
        imgurl_json = is_base64img_effective(img_base64s_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['binary_data_base64'] = img_base64s_j
            del yml_config['image_urls']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    else:
        msg = '图片无效: 图片URL或图片base64不能同时为空'
        logger.exception(f'{msg}  \n  {request_new}')
        return ModelOutput(status=-200, msg='图片无效: 图片URL或图片base64不能同时为空')

    # 图片质量
    # yml_config['jpg_quality'] = request_new["img_quality"]

    print("____________________________________________")
    print(yml_config)
    print("____________________________________________")
    # 初始化comfyui 请求
    visual_service = VisualService()
    visual_service.set_ak(config['ak'])
    visual_service.set_sk(config['sk'])
    try:
        # comfyui 同步请求 此功能不支持异步请求
        resp_json = visual_service.cv_process(yml_config)
        print("____________________________________________")
        print(resp_json)
        print("____________________________________________")
        # comfyui 异步请求
        # resp = visual_service.cv_submit_task( yml_config)
        # comfyui 异步查询任务
        # resp = visual_service.cv_get_result(yml_config)
        img_url = []
        # 解析响应结果 status
        if 'code' in resp_json:
            if resp_json['code'] == 10000 and 'data' in resp_json:
                image_base64 = resp_json.get("data", {}).get("binary_data_base64", [])
                if len(image_base64) > 0:
                    for i in image_base64:
                        upload_rsp = HuaWeiObs(config['OBS']).upload_img_base64(i)
                        img_url.append(upload_rsp['url'])
                    return ModelOutput(status=-200, msg=msg, image_urls=img_url)
                    # if upload_rsp.get("status") == 200:
                    #     img_url_obj = upload_rsp['url']
                    #     logger.info(f'成功：\n  {image_urls}  \n  {request_new}  \n  {resp_json}')
                    #     return ModelOutput(status = 200, msg = "成功",image_urls = [img_url_obj], list=resp_json) 
                    # else:
                    #     msg = f"任务结果获取失败：{upload_rsp['msg']}"
                    #     return ModelOutput(status = -200, msg = msg) 
                else:
                    return ModelOutput(status=-200, msg=msg)
                    return ModelOutput(status=-200, msg="任务创建失败: 没有拿到结果图片", image_urls=image_urls,
                                       list=resp_json)
            else:
                # {resp_json['message']}
                msg = f"任务结果获取失败：{resp_json['message']}"
                logger.exception(f'{msg}  \n  {request_new}')
                return ModelOutput(status=-200, msg=msg)
        else:
            msg = f"任务结果获取失败：响应异常"
            logger.exception(f'{msg}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    except Exception as e:
        msg = str(e)
        # 转换成json
        exception_str = ast.literal_eval(str(e)).decode('utf-8')
        exception_json = json.loads(exception_str)

        # 判断是否是有效的
        if 'message' in exception_json:
            msg = f"任务创建失败：{exception_json['message']}"

        logger.exception(f'{msg}  {e}  \n  {request_new}')
        return ModelOutput(status=-200, msg=msg)


# *****************************************************************************
"""
    Notes: comfyui 图片智能分割路由
    User: cjs
    Time: 2025/05/07
"""


@router.post(
    "/braincut",
    response_model=ModelOutput,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
# 图片智能分割路由方法
async def braincut(
        request_old: Request,
        # 图片Url:  img_urls => image_urls
        img_urls: Optional[List[str]] = Form(default=[]),
        # 图片Base64: img_base64s => binary_data_base64
        img_base64s: Optional[List[str]] = Form(default=[])
):
    """
        Notes: comfyui 图片智能分割路由方法
        User: cjs
        Time: 2025/05/07
    """

    # 获取当前时间
    # now_formatted_time = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")

    # 初始化参数
    request_new = {}

    # 初始化错误信息
    msg = ""

    # 获取用户token
    user_token = request_old.headers.get("token", "")
    if user_token == "":
        return ModelOutput(status=-200, msg=f"用户Token不能为空")

    # 获取用户数据  后补

    # 获取参数类型
    request_type = request_old.headers.get("Content-Type", "")
    if "application/json" in request_type:
        try:
            json_body = await request_old.json()
            request_new = json_body
        except Exception as e:
            msg = "参数错误: 解析失败"
            logger.exception(f'{msg}: {str(e)}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    else:
        request_new = {
            "img_urls": img_urls,
            "img_base64s": img_base64s
        }

    # 图片参数字典
    yml_config = {**config['imgtool_braincut'], **config['imgtool_share']}

    # 图片限制大小字节
    img_size_restrict = [0, 5 * 1024 * 1024]

    # 图片限制宽
    img_width_restrict = [128, 4096]

    # 图片限制高
    img_height_restrict = [128, 4096]

    # 图片URL
    img_urls_j = request_new["img_urls"]

    # 图片base64
    img_base64s_j = request_new["img_base64s"]

    # 验证 图片是否有效
    if type(img_urls_j) is list and len(img_urls_j) > 0:
        imgurl_json = is_webimg_effective(img_urls_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['image_urls'] = img_urls_j
            del yml_config['binary_data_base64']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    elif type(img_base64s_j) is list and len(img_base64s_j) > 0:
        imgurl_json = is_base64img_effective(img_base64s_j, img_size_restrict, img_width_restrict, img_height_restrict)
        if imgurl_json['status'] == 200:
            yml_config['binary_data_base64'] = img_base64s_j
            del yml_config['image_urls']
        else:
            logger.exception(f'{imgurl_json["logmsg"]}  \n  {request_new}')
            return ModelOutput(status=-200, msg=imgurl_json["msg"])
    else:
        msg = '图片无效: 图片URL或图片base64不能同时为空'
        logger.exception(f'{msg}  \n  {request_new}')
        return ModelOutput(status=-200, msg='图片无效: 图片URL或图片base64不能同时为空')

    # 图片质量
    # yml_config['jpg_quality'] = request_new["img_quality"]
    yml_config['return_format'] = 3

    print("____________________________________________")
    print(yml_config)
    print("____________________________________________")
    # 初始化comfyui 请求
    visual_service = VisualService()
    visual_service.set_ak(config['ak'])
    visual_service.set_sk(config['sk'])
    try:
        # comfyui 同步请求 此功能不支持异步请求
        resp_json = visual_service.cv_process(yml_config)
        print("____________________________________________")
        print(resp_json)
        print("____________________________________________")
        # comfyui 异步请求
        # resp = visual_service.cv_submit_task( yml_config)
        # comfyui 异步查询任务
        # resp = visual_service.cv_get_result(yml_config)
        img_url = []
        # 解析响应结果 status
        if 'code' in resp_json:
            if resp_json['code'] == 10000 and 'data' in resp_json:
                image_base64 = resp_json.get("data", {}).get("binary_data_base64", [])
                if len(image_base64) > 0:
                    for i in image_base64:
                        upload_rsp = HuaWeiObs(config['OBS']).upload_img_base64(i)
                        img_url.append(upload_rsp['url'])
                    return ModelOutput(status=-200, msg=msg, image_urls=img_url)
                    # if upload_rsp.get("status") == 200:
                    #     img_url_obj = upload_rsp['url']
                    #     logger.info(f'成功：\n  {image_urls}  \n  {request_new}  \n  {resp_json}')
                    #     return ModelOutput(status = 200, msg = "成功",image_urls = [img_url_obj], list=resp_json) 
                    # else:
                    #     msg = f"任务结果获取失败：{upload_rsp['msg']}"
                    #     return ModelOutput(status = -200, msg = msg) 
                else:
                    return ModelOutput(status=-200, msg=msg)
                    return ModelOutput(status=-200, msg="任务创建失败: 没有拿到结果图片", image_urls=image_urls,
                                       list=resp_json)
            else:
                # {resp_json['message']}
                msg = f"任务结果获取失败：{resp_json['message']}"
                logger.exception(f'{msg}  \n  {request_new}')
                return ModelOutput(status=-200, msg=msg)
        else:
            msg = f"任务结果获取失败：响应异常"
            logger.exception(f'{msg}  \n  {request_new}')
            return ModelOutput(status=-200, msg=msg)
    except Exception as e:
        msg = str(e)
        # 转换成json
        exception_str = ast.literal_eval(str(e)).decode('utf-8')
        exception_json = json.loads(exception_str)

        # 判断是否是有效的
        if 'message' in exception_json:
            msg = f"任务创建失败：{exception_json['message']}"

        logger.exception(f'{msg}  {e}  \n  {request_new}')
        return ModelOutput(status=-200, msg=msg)
