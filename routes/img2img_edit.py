import re
from datetime import datetime
from typing import Literal
from typing import Optional, List

from fastapi import APIRouter, Depends, status, Form, Request
from pydantic import BaseModel, Field
from volcengine.visual.VisualService import VisualService

from app import verify_api_key
from core.core import load_config, get_logger, submit_multi_task


# 输入数据模型
class ModelInput(BaseModel):
    """
    输入数据模型，用于图像编辑接口
    """
    user_id: int
    req_key: Literal['byteedit_v2.0'] = 'byteedit_v2.0'
    prompt: str = ""
    seed: int = Field(-1)
    scale: float = Field(0.5, gt=0, lt=1)
    image_num: int = Field(1, description="生成图片张数")  # 使用 image_num 替代 image_count
    image_urls: List[str]  # 输入图片，通过数组形式传入图片 URL


# 输出数据模型
class ModelOutput(BaseModel):
    """
    输出数据模型
    """
    status: int
    msg: str
    image_urls: List[str]  # 返回编辑后生成图片的保存路径
    list: Optional[List] = None


router = APIRouter()

# 加载全局配置文件
config = load_config("./config/main_config.yml")
# 实例化一个日志
logger = get_logger(__name__, config["logger_file"])


@router.post(
    "/img2img_edit",
    response_model=ModelOutput,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def img2img_edit(
        request: Request,
        user_id: Optional[int] = Form(None),
        req_key: Optional[str] = Form("byteedit_v2.0"),
        prompt: Optional[str] = Form(""),
        seed: Optional[int] = Form(-1),
        scale: Optional[float] = Form(0.5),
        image_num: Optional[int] = Form(1),  # 使用 image_num 参数
        image_urls: Optional[List[str]] = Form(None)
):
    """
    图像编辑接口
    - 输入图：通过 image_urls 字段传入待编辑图片 URL 数组（仅支持1张图片）
    - prompt：编辑指令文本，必填
    - seed, scale 等参数用于控制编辑效果
    - 其他参数由请求数据获得；return_url 参数只在配置文件中定义，默认不返回图片链接。
    """
    now = datetime.now()
    now_formatted_time = now.strftime("%Y-%m-%d-%H-%M-%S")
    logger.info(f"[{now_formatted_time}] Received /img2img_edit request.")

    req_data = {}

    content_type = request.headers.get("Content-Type", "")
    if "application/json" in content_type:
        try:
            json_body = await request.json()
            req_data = json_body
            logger.info(f"Request JSON body: {req_data}")
        except Exception as e:
            logger.error(f"JSON parse error: {e}")
            return ModelOutput(status=400, msg=f"JSON解析错误: {str(e)}", image_urls=[], llm_prompts=[])
    else:
        req_data = {
            "user_id": user_id,
            "req_key": req_key,
            "prompt": prompt,
            "seed": seed,
            "scale": scale,
            "image_num": image_num,
            "image_urls": image_urls
        }
        logger.info(f"Request form data: {req_data}")

    try:
        req_model = ModelInput(**req_data)
        logger.info(f"Parsed ModelInput: {req_model.model_dump()}")
    except Exception as e:
        logger.error(f"参数错误: {e}")
        return ModelOutput(status=400, msg=f"参数错误: {str(e)}", image_urls=[], llm_prompts=[])

    if req_model.prompt.strip() == "":
        logger.warning("prompt 为空")
        return ModelOutput(status=400, msg="prompt不能为空", image_urls=[], llm_prompts=[])
    if not req_model.image_urls or len(req_model.image_urls) == 0:
        logger.warning("image_urls 为空")
        return ModelOutput(status=400, msg="image_urls不能为空", image_urls=[], llm_prompts=[])

    # 验证每个图片 URL 的格式
    url_pattern = r'^(https?|ftp)://[^\s/$.?#].[^\s]*$'
    for url in req_model.image_urls:
        if not re.match(url_pattern, url):
            logger.error("参数错误: image_urls 中存在格式不正确的 URL")
            return ModelOutput(status=400, msg="参数错误: image_urls 格式不正确", image_urls=[], llm_prompts=[])

    # 实例化视觉服务并设置认证
    visual_service = VisualService()
    visual_service.set_ak(config["ak"])
    visual_service.set_sk(config["sk"])

    # 将模型数据转换为字典，并删除不需要的 user_id 参数
    update_dict = req_model.model_dump()
    del update_dict["user_id"]
    # 合并配置文件和请求数据，生成最终任务参数
    image2image_edit_config = {**config["image2image_edit"], **update_dict}
    logger.info(f"Final configuration for image edit task: {image2image_edit_config}")

    # 上传图片到华为 OBS，使用 submit_multi_task 来提交并处理多个图片生成任务
    multi_task_result = await submit_multi_task(
        visual_service,
        image2image_edit_config,
        obs_cfg=config['OBS'],
        image_num=req_model.image_num,
        poll_num=config['poll_num'],
        poll_time=config['poll_time'],
        image_format='png'
    )

    return ModelOutput(
        **multi_task_result
    )
