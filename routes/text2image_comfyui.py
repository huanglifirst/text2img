#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
from datetime import datetime
from typing import List, Optional, Literal, Dict, Any

import requests
from fastapi import APIRouter, Depends, status, Request
from pydantic import BaseModel, Field
from volcengine.visual.VisualService import VisualService

from app import verify_api_key
from core.core import load_config, get_logger, submit_multi_task, async_range
from core.comfyui_client import comfyui_text_to_image_multi_upload
from core.database import AsyncSqlRunner

router = APIRouter()
cfg = load_config("./config/main_config.yml")
logger = get_logger(__name__, cfg["logger_file"])

# —— 翻译相关常量 —— #
WWW_API_URL = "https://data.justeasy.cn"
TRANSLATE_SIGN = "shsdaawewrf21pdfaassfasdfldsfga893ooihafnxadfjals"

# —— 固定正向词 —— #
FIXED_ZHI_WORD = ",Reality, photos, images, cameras"
FIXED_E2D_WORD = ", Masterpiece, high quality, best quality, super detail, full detail"

# —— 基于 basestyle 的反向词 —— #
NEGATIVE_LABEL_BASE2 = (
    "ziprealism_neg, Blurring, distortion, deformation, malformed hands, ugly, ziprealism_neg"
)
NEGATIVE_LABEL_BASE3 = (
    "Low quality, twisted, ugly, monster, nude, sexual intercourse, pornography, nudity, violence, murder, perversion, "
    "low quality, worst quality, sex girl, sexy, bad anatomy, watermark, text, signature, blurry, messy, Low quality, "
    "Bad artist Sketch, cropped, out of frame, worst quality, Low quality, jpeg artefacts, badhandv4, FastNegativeV2"
)
FILL_NEGATIVE_LABEL = (
    ",monster,nude,female,sex,porn,nude,violence,murder,perversion,finger,stump,arm,body,nude,nipple,sexual organs"
)

# —— 火山模型（VolcEngine）输入模型 —— #
class ModelInput(BaseModel):
    user_id: Optional[int]
    # 固定使用 high_aes_general_v21_L，不再接收其他 req_key
    req_key: str = "high_aes_general_v21_L"
    prompt: str
    image_num: int = Field(1, gt=0)
    req_schedule_conf: Literal["general_v20_9B_pe", "general_v20_9B_rephraser"] = "general_v20_9B_pe"
    llm_seed: int = -1
    seed: int = -1
    scale: float = Field(3.5, gt=1, le=10)
    ddim_steps: int = Field(25, gt=1, le=100)
    # 允许 256 < width ≤ 1024
    width: int = Field(512, gt=256, le=1024)
    # 允许 256 < height ≤ 1024
    height: int = Field(512, gt=256, le=1024)
    use_pre_llm: bool = False
    use_sr: bool = False

# —— ComfyUI 输入模型 —— #
class ComfyUIImageInput(BaseModel):
    user_id: Optional[int] = Field(None)
    prompt: str = Field(..., description="正向 prompt 文本")
    basestyle: Literal[2, 3] = Field(2, description="模型类型：2 质感，3 二次元")
    ptype: Literal[1, 2, 3] = Field(1, description="图片高度类型：1→512px，2→768px，3→1024px")
    picpercent: Literal["1:1", "3:2", "2:3", "4:3", "3:4", "16:9"] = Field("1:1")
    image_num: int = Field(1, ge=1, le=5)
    # 前端不传 steps，保持默认 20
    cfg_scale: float = Field(7.0, ge=1.0, le=10.0)
    style_id: Optional[int] = Field(None)
    stylestrength: float = Field(0.75, ge=0.0, le=1.0)
    cnweight: float = Field(1.0)
    uid: str = Field("anonymous")
    extra: Dict[str, Any] = Field({})

    class Config:
        extra = "allow"

# —— 统一输出模型 —— #
class Text2ImageOutput(BaseModel):
    status: int
    msg: str
    image_urls: List[str]
    list: Optional[List[Any]] = None

@router.post(
    "/text2image",
    response_model=Text2ImageOutput,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def text2image(request: Request):
    """
    统一文生图接口：根据 classify 调度火山模型或 ComfyUI；
    前端不传 steps，使用各自默认采样步数（火山 25，ComfyUI 20）。
    """
    now_str = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")
    logger.info(f"Request at {now_str}")

    # 1. 解析请求（JSON 或 Form）
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            raw = await request.json()
        except Exception as e:
            return Text2ImageOutput(status=400, msg=f"JSON 解析错误: {e}", image_urls=[], list=[])
    else:
        form = await request.form()
        raw = dict(form)
        # 类型转换（不含 steps）
        cast_map = {
            "user_id": int,
            "classify": int,
            "ptype": int,
            "image_num": int,
            "cfg_scale": float,
            "style_id": int,
            "stylestrength": float,
            "cnweight": float,
        }
        for k, caster in cast_map.items():
            if k in raw and raw[k] != "":
                try:
                    raw[k] = caster(raw[k])
                except:
                    pass
        if "extra" in raw and isinstance(raw["extra"], str):
            try:
                raw["extra"] = json.loads(raw["extra"])
            except:
                raw["extra"] = {}

    # 2. 校验 classify
    if "classify" not in raw:
        return Text2ImageOutput(status=400, msg="缺少 classify 参数", image_urls=[], list=[])
    classify = int(raw["classify"])

    # 3. 火山模型分支
    if classify == 5944 and not raw.get("style_id"):
        # 3.1 映射 cfg_scale -> scale
        raw["scale"] = raw.get("cfg_scale", 3.5)
        # 3.2 计算宽高（与 ComfyUI 完全一致）
        height_map = {1: 512, 2: 768, 3: 1024}
        ratio_map = {
            "1:1": (1, 1), "3:2": (3, 2), "2:3": (2, 3),
            "4:3": (4, 3), "3:4": (3, 4), "16:9": (16, 9),
        }
        ptype_val = raw.get("ptype", 1)
        picpercent_val = raw.get("picpercent", "1:1")
        max_side = height_map.get(ptype_val, 512)
        num, den = ratio_map.get(picpercent_val, (1, 1))
        if num >= den:
            width = max_side
            height = int(max_side * den / num)
        else:
            height = max_side
            width = int(max_side * num / den)
        raw["width"], raw["height"] = width, height

        # 3.3 构造并校验 ModelInput
        sd_keys = [
            "user_id", "req_key", "prompt", "image_num",
            "req_schedule_conf", "llm_seed", "seed",
            "scale", "ddim_steps", "width", "height",
            "use_pre_llm", "use_sr",
        ]
        req_data = {k: raw[k] for k in sd_keys if k in raw}
        try:
            req_model = ModelInput(**req_data)
        except Exception as e:
            return Text2ImageOutput(status=400, msg=f"参数错误: {e}", image_urls=[], list=[])
        if not req_model.prompt.strip():
            return Text2ImageOutput(status=400, msg="prompt 不能为空", image_urls=[], list=[])

        # 3.4 提交火山视觉服务任务
        vs = VisualService()
        vs.set_ak(cfg["ak"])
        vs.set_sk(cfg["sk"])
        cfg2 = {**cfg.get("text2image_2_1", {}), **req_model.model_dump()}
        keep_keys = cfg.get("text2image_2_1", {}).get("model_keys", [])
        for k in list(cfg2):
            if k not in keep_keys:
                cfg2.pop(k)
        logger.info(f"VolcEngine 参数: {cfg2}")
        try:
            res = await submit_multi_task(
                vs,
                cfg2,
                obs_cfg=cfg["OBS"],
                image_num=req_model.image_num,
                poll_num=cfg.get("poll_num", 300),
                poll_time=cfg.get("poll_time", 1),
                image_format="png",
            )
        except Exception as e:
            logger.error(f"VolcEngine 生成失败: {e}")
            return Text2ImageOutput(status=-200, msg=f"生成失败: {e}", image_urls=[], list=[])
        res.setdefault("list", [])
        return Text2ImageOutput(**res)

    # 4. ComfyUI 分支
    raw["basestyle"] = 3 if classify == 5948 else 2
    try:
        payload = ComfyUIImageInput(**raw)
    except Exception as e:
        return Text2ImageOutput(status=400, msg=f"参数错误: {e}", image_urls=[], list=[])
    if not payload.prompt.strip():
        return Text2ImageOutput(status=400, msg="prompt 不能为空", image_urls=[], list=[])

    # 4.1 翻译
    en = payload.prompt
    try:
        t_url = f"{WWW_API_URL.rstrip('/')}/home/translate/youdaotrans.php"
        t_pd = {"keyword": en, "from": "zh-CHS", "to": "en", "sign": TRANSLATE_SIGN}
        t_h = {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Mozilla/5.0"}
        r = requests.post(t_url, data=t_pd, headers=t_h, timeout=5)
        r.raise_for_status()
        jr = r.json()
        if jr.get("status") == 200:
            en = jr["list"].get("translation", en)
    except Exception as e:
        logger.warning(f"翻译失败: {e}")

    # 4.2 LoRA 风格查询
    lora_s = ""
    if payload.style_id:
        try:
            db = AsyncSqlRunner(cfg["Mysql"])
            sql = (
                f"SELECT title_en, infos_en FROM ai_style "
                f"WHERE id={payload.style_id} AND is_del=0 LIMIT 1"
            )
            rows = await db.read_data(sql)
        except Exception as e:
            rows = None
            logger.error(f"DB 查询失败: {e}")
        if rows:
            t_en, i_en = rows[0][0], rows[0][1]
            lora_s = f",<lora:{t_en}:{i_en}>" if i_en else f",<lora:{t_en}>"
    if lora_s:
        en += lora_s

    # 4.3 正向 & 负向 & loraname
    if payload.basestyle == 2:
        en += FIXED_ZHI_WORD
        neg = NEGATIVE_LABEL_BASE2 + FILL_NEGATIVE_LABEL
        lname = "sdxlcwyhjz16"
    else:
        en += FIXED_E2D_WORD
        neg = NEGATIVE_LABEL_BASE3 + FILL_NEGATIVE_LABEL
        lname = "bfgqhb"

    # 4.4 计算宽高（同上）
    height_map = {1: 512, 2: 768, 3: 1024}
    ratio_map = {
        "1:1": (1, 1), "3:2": (3, 2), "2:3": (2, 3),
        "4:3": (4, 3), "3:4": (3, 4), "16:9": (16, 9),
    }
    max_side = height_map[payload.ptype]
    num, den = ratio_map[payload.picpercent]
    if num >= den:
        width = max_side
        height = int(max_side * den / num)
    else:
        height = max_side
        width = int(max_side * num / den)

    # 4.5 构造 ComfyUI 参数
    info: Dict[str, Any] = {
        "user_input": en,
        "negativelabel": neg,
        "basestyle": payload.basestyle,
        "width": width,
        "height": height,
        "out_num": payload.image_num,
        # 使用默认 steps=20
        "steps": payload.steps,
        "textstrength": payload.cfg_scale,
        "loraname": lname,
        "stylestrength": payload.stylestrength,
        "cnweight": payload.cnweight,
        "uid": payload.uid,
        "server_url": cfg.get("comfyui_server_url", ""),
    }
    info.update(payload.extra or {})
    logger.info(f"ComfyUI 参数: {info}")

    res = await comfyui_text_to_image_multi_upload(
        info, cfg.get("OBS", {}), cfg.get("poll_num", 300), cfg.get("poll_time", 1)
    )
    return Text2ImageOutput(
        status=res.get("status", -200),
        msg=res.get("msg", ""),
        image_urls=res.get("image_urls", []),
        list=res.get("list", []),
    )
