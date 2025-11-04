"""
ComfyUI 客户端
==========================

- 提供同步文生图接口（comfyui_text_to_image）
- 提供获取历史接口（get_comfyui_history）
- 提供异步批量生成并上传华为 OBS 方法（comfyui_text_to_image_multi_upload）

"""

import asyncio
import json
import logging
import random
from typing import Any, Dict, List

import requests

from .database import HuaWeiObs

logger = logging.getLogger(__name__)


def postai(url: str, data: Any, timeout: int = 60) -> Any:
    headers = {"Content-Type": "application/json"}
    resp = requests.post(url, headers=headers, data=json.dumps(data), timeout=timeout)
    try:
        resp.raise_for_status()  # 触发 400 异常
    except requests.HTTPError:
        # 关键：打印 ComfyUI 返回的错误体
        logger.error(f"[ComfyUI‑400] {resp.text}")
        raise
    return resp.json()


logger = logging.getLogger(__name__)


def get_comfy_override_settings(style: int) -> Dict[str, str]:
    """根据 basestyle 返回检查点、VAE、采样器等覆盖参数"""
    style_map = {
        1: {
            "sd_model_checkpoint": "realisticmerged_v1.0.safetensors",
            "sd_vae": "vae-ft-mse-840000-ema-pruned.safetensors",
            "sampler_name": "euler",
            "scheduler": "karras",
            "sd_change_checkpoint": "control_v11p_sd15_inpaint_fp16.safetensors",
        },
        2: {
            "sd_model_checkpoint": "sd_xl_base_1.0.safetensors",
            "sd_vae": "sdxl_vae1.0.safetensors",
            "sampler_name": "dpmpp_3m_sde",
            "scheduler": "karras",
            "sd_change_checkpoint": "Kataragi_inpaintXL-fp16.safetensors",
        },
        3: {
            "sd_model_checkpoint": "majicmixFantasy_v30.safetensors",
            "sd_vae": "vae-ft-mse-840000-ema-pruned.safetensors",
            "sampler_name": "dpmpp_2m",
            "scheduler": "karras",
            "sd_change_checkpoint": "control_v11p_sd15_inpaint_fp16.safetensors",
        },
    }
    return style_map.get(style, {})


def get_controlnet_settings(info: Dict[str, Any]) -> Dict[str, Any]:
    """根据 basestyle 或 type 补充 ControlNet 权重与前处理节点"""
    if info.get("basestyle") == 2:
        info["cn"] = "diffusers_xl_depth_full.safetensors"
        info["cninput"] = {
            "inputs": {"a": 6.28, "bg_threshold": 0.1, "resolution": 512, "image": ["12", 0]},
            "class_type": "MiDaS-DepthMapPreprocessor",
            "_meta": {"title": "MiDaS-DepthMapPreprocessor"},
        }
    elif info.get("type") == 3:
        info["cn"] = "control_v11p_sd15_lineart_fp16.safetensors"
        info["cninput"] = {
            "inputs": {"threshold": 31, "resolution": 512, "image": ["12", 0]},
            "class_type": "Scribble_XDoG_Preprocessor",
            "_meta": {"title": "ScribbleXDoGPreprocessor"},
        }
    else:
        info["cn"] = "control_v11p_sd15_lineart_fp16.safetensors"
        info["cninput"] = {
            "inputs": {"guassian_sigma": 6, "intensity_threshold": 8, "resolution": 512, "image": ["12", 0]},
            "class_type": "LineartStandardPreprocessor",
            "_meta": {"title": "LineArtStandard"},
        }
    return info


def get_service_api_url(info: Dict[str, Any], api_type: int = 1) -> str:
    """拼接 ComfyUI 服务 API URL，必须在 info 中提供 server_url"""
    type_map = {1: "prompt", 2: "upload/image", 3: "upload/mask", 4: "view", 5: "history/"}
    method = type_map.get(api_type)
    if not method:
        raise ValueError(f"Unknown api_type: {api_type}")
    if api_type == 5:
        method += str(info.get("prompt_id", ""))
    base_url = info.get("server_url")
    if not base_url:
        raise ValueError("`server_url` must be provided in info and come from main_config.yml")
    return f"{base_url.rstrip('/')}/{method}"


def postai(url: str, data: Any, timeout: int = 60) -> Any:
    headers = {"Content-Type": "application/json"}
    resp = requests.post(url, headers=headers, data=json.dumps(data), timeout=timeout)
    try:
        resp.raise_for_status()
    except requests.HTTPError:
        # 打印出 ComfyUI 的完整错误返回
        logger.error(f"[ComfyUI ERROR] {resp.status_code} {resp.text}")
        raise
    return resp.json()


def comfyui_text_to_image(info: Dict[str, Any]) -> Dict[str, Any]:
    """ComfyUI 文生图（同步）"""
    basestyle = info.get("basestyle", 1)
    override = get_comfy_override_settings(basestyle)
    client_id = f"90359c68-ef47-774e-05b7-12736{info.get('uid', '')}"
    seed = random.randint(1, 10 ** 15)

    # 每个键代表一个生成步骤
    prompt = {
        "1": {"inputs": {"ckpt_name": override["sd_model_checkpoint"]}, "class_type": "CheckpointLoaderSimple",
              "_meta": {"title": "Load Checkpoint"}},
        "2": {"inputs": {"stop_at_clip_layer": -1, "clip": ["1", 1]}, "class_type": "CLIPSetLastLayer",
              "_meta": {"title": "CLIP Set Last Layer"}},
        "3": {"inputs": {"text": info["user_input"], "clip": ["10", 1]}, "class_type": "CLIPTextEncode",
              "_meta": {"title": "CLIP Text Encode (Prompt)"}},
        "4": {"inputs": {"text": info.get("negativelabel", ""), "clip": ["10", 1]}, "class_type": "CLIPTextEncode",
              "_meta": {"title": "CLIP Text Encode (Negative)"}},
        "5": {"inputs": {"seed": seed, "steps": info.get("steps", 20), "cfg": info.get("textstrength"),
                         "sampler_name": override["sampler_name"], "scheduler": override["scheduler"], "denoise": 1,
                         "model": ["10", 0], "positive": ["3", 0], "negative": ["4", 0], "latent_image": ["6", 0]},
              "class_type": "KSampler", "_meta": {"title": "KSampler"}},
        "6": {
            "inputs": {
                "width": info["width"],
                "height": info["height"],
                "batch_size": info["out_num"],
            },
            "class_type": "EmptyLatentImage",
            "_meta": {"title": "Empty Latent Image"},
        },
        "7": {"inputs": {"samples": ["5", 0], "vae": ["8", 0]}, "class_type": "VAEDecode",
              "_meta": {"title": "VAE Decode"}},
        "8": {"inputs": {"vae_name": override["sd_vae"]}, "class_type": "VAELoader", "_meta": {"title": "Load VAE"}},
        "40": {"inputs": {"filename_prefix": "ComfyUI", "images": ["7", 0]}, "class_type": "SaveImage",
               "_meta": {"title": "Save Image"}},
        "10": {"inputs": {"lora_name": f"{info.get('loraname','')}.safetensors",
                          "strength_model": info.get("stylestrength"), "strength_clip": 1, "model": ["1", 0],
                          "clip": ["2", 0]}, "class_type": "LoraLoader", "_meta": {"title": "Load LoRA"}},
    }
    if not info.get("loraname"):
        prompt["3"]["inputs"]["clip"] = ["2", 0]
        prompt["4"]["inputs"]["clip"] = ["2", 0]
        prompt["5"]["inputs"]["model"] = ["1", 0]
        prompt.pop("10", None)

    payload = {"client_id": client_id, "prompt": prompt}
    url = get_service_api_url(info, 1)
    return postai(url, payload)


def get_comfyui_history(info: Dict[str, Any]) -> Any:
    """获取 ComfyUI 历史（同步）"""
    prompt_id = info.get("prompt_id")
    if not prompt_id:
        return None
    url = get_service_api_url(info, 5)
    resp = requests.get(url)
    resp.raise_for_status()
    return resp.json()


async def comfyui_text_to_image_multi_upload(
        info: Dict[str, Any], obs_cfg: Dict[str, Any], poll_num: int = 20, poll_time: int = 1
) -> Dict[str, Any]:
    """
    异步批量生成 ComfyUI 文生图，并上传到华为 OBS。

    必须在 info 中提供：out_num, server_url。
    """
    # 1. 提交任务
    try:
        submit_rsp = await asyncio.to_thread(comfyui_text_to_image, info)
    except Exception as e:
        return {"status": -200, "msg": f"提交任务失败: {e}", "image_urls": [], "list": []}
    prompt_id = submit_rsp.get("prompt_id")
    if not prompt_id:
        return {"status": -200, "msg": "ComfyUI 未返回 prompt_id", "image_urls": [], "list": [submit_rsp]}
    info["prompt_id"] = prompt_id

    # 2. 轮询历史
    history_json = None
    for _ in range(poll_num):
        try:
            hist = await asyncio.to_thread(get_comfyui_history, info)
        except Exception:
            await asyncio.sleep(poll_time)
            continue
        body = hist.get(prompt_id, {}) if isinstance(hist, dict) else {}
        if any("images" in node for node in body.get("outputs", {}).values()):
            history_json = hist
            break
        await asyncio.sleep(poll_time)
    if history_json is None:
        return {"status": -200, "msg": "获取结果超时", "image_urls": [], "list": []}

    # 3. 解析并上传 OBS
    pid, hist_body = next(iter(history_json.items()))
    urls: List[str] = []
    for node_out in hist_body.get("outputs", {}).values():
        for img in node_out.get("images", []):
            filename = img.get("filename")
            subfolder = img.get("subfolder", "")
            view_url = f"{info['server_url'].rstrip('/')}/view?filename={filename}&subfolder={subfolder}"
            upload_rsp = await asyncio.to_thread(HuaWeiObs(obs_cfg).upload_img_url, view_url)
            if upload_rsp.get("status") == 200:
                urls.append(upload_rsp.get("url"))
    return {"status": 200, "msg": "success", "image_urls": urls, "list": [history_json]}
