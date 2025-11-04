from datetime import datetime
from typing import Optional, Literal, List

from fastapi import APIRouter, Depends, status, Form, Request
from pydantic import BaseModel, Field
from volcengine.visual.VisualService import VisualService

from app import verify_api_key
from core import config
from core.core import load_config, get_logger, submit_multi_task, async_range


# 修改 ModelInput，增加 image_count 参数
class ModelInput(BaseModel):
    """
    输入数据模型
    """
    user_id: int
    req_key: Literal['high_aes_general_v21_L', 'high_aes_general_v20', 'high_aes_general_v20_L',
    'high_aes_general_v14', 'high_aes', 't2i_xl_sft'] = 'high_aes_general_v21_L'
    prompt: str = ""
    image_num: int = Field(1, gt=0)
    req_schedule_conf: Literal['general_v20_9B_pe', 'general_v20_9B_rephraser'] = Field("general_v20_9B_pe")
    llm_seed: int = Field(-1)
    seed: int = Field(-1)
    scale: float = Field(3.5, gt=1, lt=10)
    ddim_steps: int = Field(25, gt=1, lt=100)
    width: int = Field(512, gt=256, lt=768)
    height: int = Field(512, gt=256, lt=768)
    use_pre_llm: bool = Field(False)
    use_sr: bool = Field(False)


# 修改 ModelOutput，将 image_url 改为 image_urls（列表）并将 llm_prompt 改为列表
class ModelOutput(BaseModel):
    """
    输出数据模型
    """
    status: int
    msg: str
    image_urls: List[str]
    list: Optional[List] = None


# 定义一个子路由
router = APIRouter()

# 加载配置文件
config = load_config("./config/main_config.yml")
# 实例化一个日志
logger = get_logger(__name__, config["logger_file"])


@router.post(
    "/text2image_2_1",
    response_model=ModelOutput,  # 返回数据模型，FastAPI 会把该实例ModelOutput序列化成 JSON 并发送给客户端
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def text2image_2_1(
        request: Request,
        user_id: Optional[int] = Form(None),
        req_key: Optional[str] = Form("high_aes_general_v21_L"),
        prompt: Optional[str] = Form(""),
        image_num: Optional[int] = Form(1),
        req_schedule_conf: Optional[str] = Form("general_v20_9B_pe"),
        llm_seed: Optional[int] = Form(-1),
        seed: Optional[int] = Form(-1),
        scale: Optional[float] = Form(3.5),
        ddim_steps: Optional[int] = Form(25),
        width: Optional[int] = Form(512),
        height: Optional[int] = Form(512),
        use_pre_llm: Optional[bool] = Form(False),
        use_sr: Optional[bool] = Form(False),
):
    """
    通用文生图，多图片生成支持
    """
    now = datetime.now()
    now_formatted_time = now.strftime("%Y-%m-%d-%H-%M-%S")
    logger.info(f'{now_formatted_time}')

    request_data = {}

    content_type = request.headers.get("Content-Type", "")
    if "application/json" in content_type:
        try:
            json_body = await request.json()
            request_data = json_body
        except Exception as e:
            return ModelOutput(status=400, msg=f"JSON 解析错误: {str(e)}", image_urls=[])
    else:
        request_data = {
            "user_id": user_id,
            "req_key": req_key,
            "prompt": prompt,
            'image_num': image_num,
            "req_schedule_conf": req_schedule_conf,
            "llm_seed": llm_seed,
            "seed": seed,
            "scale": scale,
            "ddim_steps": ddim_steps,
            "width": width,
            "height": height,
            "use_pre_llm": use_pre_llm,
            "use_sr": use_sr,
        }

    try:
        request = ModelInput(**request_data)  # 转换为 Pydantic 模型
    except Exception as e:
        return ModelOutput(status=400, msg=f"参数错误: {str(e)}", image_urls=[])

    if request.prompt == "":
        return ModelOutput(status=400, msg="prompt不能为空", image_urls=[])

    # 实例化视觉服务并设置认证
    visual_service = VisualService()
    visual_service.set_ak(config["ak"])
    visual_service.set_sk(config["sk"])

    # 将模型数据转换为字典，并删除不需要的 user_id 参数
    update_dict = request.model_dump()
    text2image_2_1_config = {**config['text2image_2_1'], **update_dict}
    model_keys = config['text2image_2_1']['model_keys']
    input_keys = list(text2image_2_1_config.keys())

    # 删除不必要的参数
    async for i in async_range(len(text2image_2_1_config)):
        if input_keys[i] not in model_keys:
            del text2image_2_1_config[input_keys[i]]

    # 生成图片
    multi_task_result = await submit_multi_task(
        visual_service,
        text2image_2_1_config,
        obs_cfg=config['OBS'],
        image_num=request.image_num,
        poll_num=config['poll_num'],
        poll_time=config['poll_time'],
        image_format='png'
    )

    # 将数据写进mysql和redis
    # mysql,redis怎么写暂时不知，写入需要商量
    # 这块功能后续需要做对应的修改
    # sql_runner = AsyncSqlRunner()
    # await sql_runner.run_sql('INSERT INTO `ai_logs` ',())
    # redis_runner = AsyncRedisRunner()
    # await redis_runner.set_hash_field(str(request.user_id),"text2image_2_1",image_path)

    return ModelOutput(
        **multi_task_result
    )
