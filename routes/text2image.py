import json  # 用于日志记录提交数据
from datetime import datetime
from typing import Optional, Literal, List

from fastapi import APIRouter, Depends, status, Form, Request
from pydantic import BaseModel, Field
from volcengine.visual.VisualService import VisualService

from app import verify_api_key
from core import config
from core.core import load_config, get_logger, submit_multi_task
from core.database import AsyncSqlRunner


class ModelInput(BaseModel):
    """
    输入数据模型
    """
    user_id: int
    talkid: Optional[int] = None  # 对话ID，可选，空表示新会话
    req_key: Literal[
        'high_aes_general_v21_L', 'high_aes_general_v20', 'high_aes_general_v20_L',
        'high_aes_general_v14', 'high_aes', 't2i_xl_sft'
    ] = 'high_aes_general_v21_L'
    prompt: str = ""
    image_num: int = Field(1, gt=1, lt=4)
    req_schedule_conf: Literal['general_v20_9B_pe', 'general_v20_9B_rephraser'] = Field("general_v20_9B_pe")
    llm_seed: int = Field(-1)
    seed: int = Field(-1)
    scale: int = Field(3, gt=1, lt=10)
    ddim_steps: int = Field(25, gt=1, lt=100)
    picpercent: Literal["1:1", "3:2", "2:3", "4:3", "3:4", "16:9"] = "1:1"
    ptype: Literal[1, 2, 3] = 1
    style_id: Optional[int] = None


class ModelOutput(BaseModel):
    """
    输出数据模型
    """
    status: int
    msg: str
    image_urls: List[str]
    list: Optional[List] = None


router = APIRouter()

# 加载配置并初始化日志
config = load_config("./config/main_config.yml")
logger = get_logger(__name__, config["logger_file"])


@router.post(
    "",
    response_model=ModelOutput,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def text2image_2_1(
        request: Request,
        user_id: Optional[int] = Form(None),
        talkid: Optional[int] = Form(None),
        req_key: Optional[str] = Form("high_aes_general_v21_L"),
        prompt: Optional[str] = Form(""),
        image_num: Optional[int] = Form(1),
        req_schedule_conf: Optional[str] = Form("general_v20_9B_pe"),
        llm_seed: Optional[int] = Form(-1),
        seed: Optional[int] = Form(-1),
        scale: Optional[float] = Form(3.5),
        ddim_steps: Optional[int] = Form(25),
        picpercent: Optional[str] = Form("1:1"),
        ptype: Optional[int] = Form(1),
        style_id: Optional[int] = Form(None),
):
    """
    通用文生图，多图片生成支持
    """
    now = datetime.now()
    logger.info(f"请求时间: {now.strftime('%Y-%m-%d %H:%M:%S')}")

    # —— 1. 解析并校验参数 ——
    content_type = request.headers.get("Content-Type", "")
    if "application/json" in content_type:
        try:
            request_data = await request.json()
            logger.debug(f"请求 JSON 数据: {request_data}")
        except Exception as e:
            return ModelOutput(status=400, msg=f"JSON 解析错误: {e}", image_urls=[])
    else:
        request_data = {
            "user_id": user_id,
            "talkid": talkid,
            "req_key": req_key,
            "prompt": prompt,
            "image_num": image_num,
            "req_schedule_conf": req_schedule_conf,
            "llm_seed": llm_seed,
            "seed": seed,
            "scale": scale,
            "ddim_steps": ddim_steps,
            "picpercent": picpercent,
            "ptype": ptype,
            "style_id": style_id,
        }
        logger.debug(f"请求表单数据: {request_data}")

    try:
        payload = ModelInput(**request_data)
    except Exception as e:
        return ModelOutput(status=400, msg=f"参数错误: {e}", image_urls=[])
    if not payload.prompt.strip():
        return ModelOutput(status=400, msg="prompt 不能为空", image_urls=[])

    async_sql = AsyncSqlRunner(config['MYSQL'])

    # —— 2. 风格信息拼接 ——
    if payload.style_id is not None:
        sql_style = f"SELECT infos FROM ai_style WHERE id = {payload.style_id}"
        try:
            rows = await async_sql.read_data(sql_style)
            if rows and rows[0]:
                style_info = rows[0][0]
                payload.prompt = payload.prompt.rstrip() + " " + style_info
                logger.debug(f"拼接风格信息后 prompt: {payload.prompt}")
            else:
                logger.warning(f"style_id {payload.style_id} 未找到")
        except Exception as e:
            logger.warning(f"查询 style_id {payload.style_id} 异常：{e}")

    # —— 3. 计算宽高 ——
    height_map = {1: 512, 2: 768, 3: 1024}
    ratio_map = {
        "1:1": (1, 1), "3:2": (3, 2), "2:3": (2, 3),
        "4:3": (4, 3), "3:4": (3, 4), "16:9": (16, 9),
    }
    if payload.ptype not in height_map or payload.picpercent not in ratio_map:
        return ModelOutput(status=400, msg="ptype 或 picpercent 参数无效", image_urls=[])
    max_side = height_map[payload.ptype]
    num, den = ratio_map[payload.picpercent]
    if num >= den:
        width, height = max_side, int(max_side * den / num)
    else:
        width, height = int(max_side * num / den), max_side
    logger.debug(f"计算得 width={width}, height={height}")

    # —— 4. 插入或更新会话记录 ——
    if payload.talkid is None:
        # 新会话
        first_sentence = payload.prompt
        for sep in ["。", "？", "！", ".", "?", "!", "\n"]:
            idx = first_sentence.find(sep)
            if idx != -1:
                first_sentence = first_sentence[:idx + 1]
                break
        title = first_sentence.strip()
        talk_sql = (
            "INSERT INTO ai_user_talklog "
            "(title, type, uid, content, addtime) VALUES (%s, %s, %s, %s, %s)"
        )
        talk_vals = (title, 1, payload.user_id, payload.prompt, int(now.timestamp()))
        conn = await async_sql.connect_mysql()
        try:
            async with conn.cursor() as cur:
                await cur.execute(talk_sql, talk_vals)
                payload.talkid = cur.lastrowid
                logger.info(f"新建会话 talkid={payload.talkid}")
            await conn.commit()
        except Exception as e:
            logger.error(f"创建会话失败: {e}")
        finally:
            conn.close()
    else:
        # 更新会话最后更新时间
        upd_talk = "UPDATE ai_user_talklog SET lastupdatetime = NOW() WHERE id = %s"
        err = await async_sql.run_sql(upd_talk, (payload.talkid,))
        if err:
            logger.error(f"更新会话 {payload.talkid} lastupdatetime 失败: {err}")
        else:
            logger.info(f"已更新会话 {payload.talkid} lastupdatetime")

    # —— 5. 插入主日志 ai_pic_log ——
    pic_sql = (
        "INSERT INTO ai_pic_log "
        "(talkid, type, ptype,user_input, uid, out_num, basestyle, styleid, "
        "stylestrength, textstrength, picwidth, picheight, picpercent, "
        "prompt_id, out_pic, status, addtime, source) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    )
    pic_vals = (
        payload.talkid, 1, payload.ptype, payload.prompt, payload.user_id,
        payload.image_num, 1, payload.style_id or 0,
        0.0, payload.scale, width, height,
        payload.picpercent, "", "", 1,
        int(now.timestamp()), 'pc'
    )
    conn2 = await async_sql.connect_mysql()
    picid = None
    try:
        async with conn2.cursor() as cur:
            await cur.execute(pic_sql, pic_vals)
            picid = cur.lastrowid
            logger.info(f"插入 ai_pic_log picid={picid}")
        await conn2.commit()
    except Exception as e:
        logger.error(f"插入 ai_pic_log 失败: {e}")
    finally:
        conn2.close()

    # —— 6. 构建并过滤火山接口参数 ——
    model_data = payload.model_dump()
    # 清理不需要的字段
    for key in ["user_id", "talkid", "picpercent", "ptype", "style_id"]:
        model_data.pop(key, None)
    model_data.update(width=width, height=height)
    # 合并配置
    t2i_cfg = {**config['text2image_2_1'], **model_data}
    logger.info(f"向火山提交参数(未过滤)：{json.dumps(t2i_cfg, ensure_ascii=False)}")
    # 只保留合法 keys
    for k in list(t2i_cfg.keys()):
        if k not in config['text2image_2_1']['model_keys']:
            t2i_cfg.pop(k)
    logger.info(f"向火山提交参数(已过滤)：{json.dumps(t2i_cfg, ensure_ascii=False)}")

    visual_service = VisualService()
    visual_service.set_ak(config["ak"])
    visual_service.set_sk(config["sk"])

    # —— 7. 调用生图接口 ——
    try:
        result = await submit_multi_task(
            visual_service,
            t2i_cfg,
            obs_cfg=config['OBS'],
            image_num=payload.image_num,
            poll_num=config['poll_num'],
            poll_time=config['poll_time'],
            image_format='png'
        )
    except Exception as e:
        logger.error(f"生图异常: {e}")
        result = {"status": -200, "msg": str(e), "image_urls": [], "list": []}

    # —— 8. 更新主日志 out_pic & status ——
    status_code = 1 if result.get("status") == 200 else 2
    out_urls = result.get("image_urls", [])
    out_str = ",".join(out_urls)
    upd_pic = "UPDATE ai_pic_log SET out_pic=%s, status=%s WHERE id=%s"
    await async_sql.run_sql(upd_pic, (out_str, status_code, picid))
    logger.info(f"更新 ai_pic_log id={picid} out_pic & status={status_code}")

    # —— 9. 插入子任务日志 ai_pic_task_log ——
    fail_reasons = {}
    if status_code != 1 and result.get("msg"):
        for part in result["msg"].split(";"):
            if "failed:" in part:
                idx = int(part.split("failed:")[0].replace("figure", "").strip())
                fail_reasons[idx] = part.split("failed:")[1].strip()

    success_count = 0
    for i in range(payload.image_num):
        if i in fail_reasons:
            img_status, reason, url = 2, fail_reasons[i], ""
        else:
            img_status, reason = 1, ""
            url = out_urls[success_count] if success_count < len(out_urls) else ""
            success_count += 1

        # 从接口返回 list 中获取 prompt_id
        prompt_id = None
        try:
            ctx = result.get("list", [])[i].get("infer_ctx", {})
            prompt_id = ctx.get("log_id")
        except:
            pass

        task_sql = (
            "INSERT INTO ai_pic_task_log "
            "(picid, prompt_id, out_pic, status, failreason, addtime) "
            "VALUES (%s, %s, %s, %s, %s, %s)"
        )
        params = (
            picid, prompt_id, url,
            img_status, reason,
            int(datetime.now().timestamp())
        )
        err = await async_sql.run_sql(task_sql, params)
        if err:
            logger.error(f"插入 ai_pic_task_log 失败 picid={picid} idx={i}: {err}")
        else:
            logger.debug(f"插入 ai_pic_task_log 成功 picid={picid} idx={i}")

    return ModelOutput(**result)
