"""
基础代码，包含功能：
1. 加载yaml配置文件
2. 合并配置文件
3. 配置日志
4. 异步进程池
"""

import asyncio
import base64
import collections
import json
import logging
import os
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
from io import BytesIO

import aiofiles
import requests
import yaml
from PIL import Image
from volcengine.visual.VisualService import VisualService

from .database import HuaWeiObs

try:
    collectionsAbc = collections.abc
except AttributeError:
    collectionsAbc = collections

# 对外暴露的变量和函数
__all__ = [
    'global_config',
    'load_config',
    'aload_config',
    'merge_config',
    "AsyncProcess",
    "AsyncThread",
    'get_logger',
    'save_base64_image',
    # 'get_image_wh'
    # 'imgurl_to_base64'
    'submit_task',
    'async_range',
    'submit_task_async'
]


def get_logger(name='agent', log_file=None, log_level=logging.INFO):
    """
    配置日志

    param name: 日志名称
    param log_file: 日志文件路径
    param log_level: 日志级别
    return: logger
    """
    logger = logging.getLogger(name)

    formatter = logging.Formatter(
        '[%(asctime)s] %(name)s %(levelname)s: %(message)s',
        datefmt="%Y/%m/%d %H:%M:%S")

    stream_handler = logging.StreamHandler(stream=sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    if log_file is not None:
        log_file_folder = os.path.split(log_file)[0]
        os.makedirs(log_file_folder, exist_ok=True)
        file_handler = logging.FileHandler(log_file, 'a', encoding='utf-8')
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    logger.setLevel(log_level)

    logger.propagate = False
    return logger


def save_base64_image(base64_string: str, output_path: str):
    """
    将 Base64 编码的图像保存为图片文件。

    :param base64_string: Base64 编码的图像字符串（不包含头部信息）
    :param output_path: 图片保存路径（如 "output.png"）
    """
    if "," in base64_string:
        header, base64_data = base64_string.split(",", 1)
    else:
        base64_data = base64_string

    image_data = base64.b64decode(base64_data)

    image = Image.open(BytesIO(image_data))

    image.save(output_path)

    return True


async def async_range(n):
    for i in range(n):
        yield i


async def submit_task(visual_service,
                      model_cfg,
                      obs_cfg,
                      poll_num=20,
                      poll_time=1,
                      image_format='png'):
    """
    提交任务并获取结果

    :param visual_service: 火山视觉服务对象
    :param model_cfg: 火山模型配置
    :param poll_num: 轮询次数
    :param poll_time: 轮询间隔时间
    :param image_format: 图片格式
    :return: 任务结果和图片路径
    """

    task = visual_service.cv_sync2async_submit_task(model_cfg)
    task_json = {
        'req_key': model_cfg['req_key'],
        'task_id': task['data']['task_id']
    }
    task_result = visual_service.cv_sync2async_get_result(form=task_json)

    async for i in async_range(poll_num):
        if len(task_result['data']['binary_data_base64']) > 0 or task_result['code'] != 10000:
            break

        await asyncio.sleep(poll_time)
        task_result = visual_service.cv_sync2async_get_result(form=task_json)

    # 拼接图片保存路径（加上图片索引，避免重名）
    if len(task_result['data']['binary_data_base64']) > 0 and task_result['code'] == 10000:
        assert len(task_result['data']['binary_data_base64']) > 0
        # image_path = os.path.join(save_dir, f'{str(uuid.uuid1()).replace("-","_")}.{image_format}')
        # if not os.path.exists(save_dir):
        #     os.makedirs(save_dir)
        # await PoolExecutor.run(save_base64_image, task_result['data']['binary_data_base64'][0], image_path)
        upload_msg = await asyncio.to_thread(HuaWeiObs(obs_cfg).upload_img_base64,
                                             task_result['data']['binary_data_base64'][0], image_format)
        if upload_msg["status"] != 200:
            task_result["message"] = upload_msg["msg"]
            task_result["code"] = upload_msg['status']
        else:
            task_result["image_url"] = upload_msg["url"]
    return task_result


def postprocess_task(result_list):
    """
    处理任务结果,message只返回失败的

    :param result_list: 任务结果列表
    :return: 处理后的结果列表
    """
    output = {
        "status": 200,
        "msg": "",
        "image_urls": [],
        "list": [],
    }
    for i, result in enumerate(result_list):
        if result['code'] == 10000:
            output['image_urls'].append(result['image_url'])
            output['list'].append(json.loads(result['data']['resp_data']))
        else:
            output['status'] = -200
            output['msg'] += f"figure {i} failed:{result['message']};"

    if len(output['msg']) == 0:
        output['msg'] = "Success"

    return output


async def submit_multi_task(visual_service,
                            model_cfg,
                            obs_cfg,
                            image_num,
                            poll_num=20,
                            poll_time=1,
                            image_format='png'):
    """
    提交多个任务并获取结果

    :param visual_service: 火山视觉服务对象
    :param model_cfg: 火山模型配置
    :param obs_cfg: 华为OBS配置
    :param poll_num: 轮询次数
    :param poll_time: 轮询间隔时间
    :param image_format: 图片格式
    :return: 任务结果
    """
    task_list = []
    async for i in async_range(image_num):
        task_list.append(submit_task(visual_service,
                                     model_cfg,
                                     obs_cfg,
                                     poll_num,
                                     poll_time,
                                     image_format))

    task_result_list = await asyncio.gather(*task_list)
    task_result_list = list(task_result_list)

    return postprocess_task(task_result_list)


async def submit_task_async(model_cfg, ak, sk, img_num, save_dir="newai/user/"):
    """
    异步提交任务并获取结果
    """

    # 转出图片集
    out_imgs = []

    # 任务数据集
    task_jsons = {"tj": []}

    # 其它数据
    out_datas = []

    # 输出结果
    returnmsg = {"status": int, "msg": str, "urls": list, "datas": list}

    # 实例化一个服务
    visual_service = VisualService()
    visual_service.set_ak(ak)
    visual_service.set_sk(sk)

    # 通过循环请求来达到出图张数功能
    for _ in range(img_num):
        # 请求
        try:
            submit_task = visual_service.cv_sync2async_submit_task(model_cfg)
        except Exception as e:
            returnmsg["status"] = -200
            returnmsg["msg"] = f"创建任务：{str(e)}"
            return returnmsg
        task_json = {'req_key': model_cfg['req_key'], 'task_id': submit_task['data']['task_id']}
        task_jsons["tj"].append(task_json)
        await asyncio.sleep(0.5)
    # 轮询获取结果图
    for g in task_jsons["tj"]:
        task_result_base64 = []
        # 最多轮询10s
        for i in range(20):
            await asyncio.sleep(1)
            try:
                task_result = visual_service.cv_sync2async_get_result(form=g)
                task_result_base64 = task_result['data']['binary_data_base64']
            except Exception as e:
                returnmsg["status"] = -200
                returnmsg["msg"] = f"创建任务失败：{str(e)}"
                return returnmsg
            if len(task_result_base64) > 0:
                break
                # 结果验证
        if len(task_result_base64) == 0:
            returnmsg["status"] = -200
            returnmsg["msg"] = f"获取任务结果文件超时"
            return returnmsg

            # 上传到华为OBS
        huawei_obs = HuaWeiObs(save_dir)
        huawei_obs_json = huawei_obs.upload_img_base64(task_result_base64[0])
        if huawei_obs_json["status"] == 200:
            out_imgs.append(huawei_obs_json["url"])
            out_datas.append(json.loads(task_result['data']['resp_data']))
        else:
            returnmsg["status"] = -200
            returnmsg["msg"] = huawei_obs_json["msg"]
            return returnmsg

    returnmsg["status"] = 200
    returnmsg["msg"] = f"成功"
    returnmsg["urls"] = out_imgs
    returnmsg["datas"] = out_datas
    return returnmsg


class AsyncProcessPoolExecutor:
    """
    异步进程池，因为标准的python异步只能支持io密集型任务，不能支持cpu密集型任务
    因此使用进程池来支持cpu密集型任务
    """

    def __init__(self, max_workers=os.cpu_count()):
        """
        初始化进程池

        :param max_workers: 最大工作进程数，default=cpu核数
        """
        self.pool = ProcessPoolExecutor(max_workers=max_workers)

    async def run(self, func, *args, **kwargs):
        """
        异步执行cpu密集型任务

        :param func: 执行的函数
        :param args: 函数参数
        :param kwargs: 函数参数
        """
        loop = asyncio.get_event_loop()
        func = partial(func, *args, **kwargs)
        result = loop.run_in_executor(self.pool, func)
        return result

    def __del__(self):
        self.pool.shutdown(wait=True)


class AsyncThreadPoolExecutor:
    """
    异步线程池，将io密集型任务同步任务放到线程池中执行
    达到转换成异步的目的
    """

    def __init__(self, max_workers=os.cpu_count() * 4):
        """
        初始化线程池

        :param max_workers: 最大工作进程数，default=cpu核数*4
        """
        self.pool = ThreadPoolExecutor(max_workers=max_workers)

    async def run(self, func, *args, **kwargs):
        """
        异步执行io密集型任务

        :param func: 执行的函数
        :param args: 函数参数
        :param kwargs: 函数参数
        """
        loop = asyncio.get_event_loop()
        func = partial(func, *args, **kwargs)
        result = loop.run_in_executor(self.pool, func)
        return result

    def __del__(self):
        self.pool.shutdown(wait=True)


AsyncProcess = AsyncProcessPoolExecutor()
AsyncThread = AsyncThreadPoolExecutor()

global_config = dict()

# 子配置key
BASE_KEY = '_BASE_'


# parse and load _BASE_ recursively
def _load_config_with_base(file_path):
    """
    加载配置文件，有循环加载子配置文件功能

    :param file_path:配置文件路径
    """
    with open(file_path, "r", encoding="utf-8") as f:
        file_cfg = yaml.load(f, Loader=yaml.Loader)

    # NOTE: cfgs outside have higher priority than cfgs in _BASE_
    if BASE_KEY in file_cfg:
        all_base_cfg = dict()
        base_ymls = list(file_cfg[BASE_KEY])
        for base_yml in base_ymls:
            if base_yml.startswith("~"):
                base_yml = os.path.expanduser(base_yml)
            if not base_yml.startswith('/'):
                base_yml = os.path.join(os.path.dirname(file_path), base_yml)

            with open(base_yml) as f:
                base_cfg = _load_config_with_base(base_yml)
                all_base_cfg = merge_config(base_cfg, all_base_cfg)

        del file_cfg[BASE_KEY]
        return merge_config(file_cfg, all_base_cfg)

    return file_cfg


async def _aload_config_with_base(file_path):
    """
    load_config_with_base函数的异步实现

    :param file_path:配置文件路径
    """
    # 异步文件io
    async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
        content = await f.read()

    file_cfg = yaml.load(content, Loader=yaml.Loader)

    if BASE_KEY in file_cfg:
        all_base_cfg = dict()
        base_ymls = list(file_cfg[BASE_KEY])

        # 使用协程并发加载基配置文件
        tasks = []
        for base_yml in base_ymls:
            if base_yml.startswith("~"):
                base_yml = os.path.expanduser(base_yml)
            if not base_yml.startswith('/'):
                base_yml = os.path.join(os.path.dirname(file_path), base_yml)
            tasks.append(_aload_config_with_base(base_yml))

        # 等待所有加载完成
        base_configs = await asyncio.gather(*tasks)

        # 按顺序合并配置
        for base_cfg in base_configs:
            all_base_cfg = merge_config(base_cfg, all_base_cfg)

        del file_cfg[BASE_KEY]
        return merge_config(file_cfg, all_base_cfg)

    return file_cfg


def load_config(file_path):
    """
    加载yaml配置文件

    Args:
        file_path (str): 加载的yaml配置路径.

    Returns: 返回的是global config
    """
    _, ext = os.path.splitext(file_path)
    assert ext in ['.yml', '.yaml'], "only support yaml files for now"

    # load config from file and merge into global config
    cfg = _load_config_with_base(file_path)
    cfg['filename'] = os.path.splitext(os.path.split(file_path)[-1])[0]
    merge_config(cfg)

    return global_config


async def aload_config(file_path):
    """
    load_config函数的异步版本

    Args:
        file_path (str): 加载的yaml配置路径.

    Returns: 返回的是global config
    """
    _, ext = os.path.splitext(file_path)
    assert ext in ['.yml', '.yaml'], "only support yaml files for now"

    # load config from file and merge into global config
    cfg = await _aload_config_with_base(file_path)
    cfg['filename'] = os.path.splitext(os.path.split(file_path)[-1])[0]
    merge_config(cfg)

    return global_config


def dict_merge(dct, merge_dct):
    """
    合并两个配置文件，merge_dct的优先级要更高一些

    Returns: dct
    """
    for k, v in merge_dct.items():
        if (k in dct and isinstance(dct[k], dict) and
                isinstance(merge_dct[k], collectionsAbc.Mapping)):
            dict_merge(dct[k], merge_dct[k])
        else:
            dct[k] = merge_dct[k]
    return dct


def merge_config(config, another_cfg=None):
    """
    合并两个配置文件，config优先级更高

    Returns: global config
    """
    global global_config
    dct = another_cfg or global_config
    return dict_merge(dct, config)


def get_image_wh(url):
    """
    获取网络图片大小
    """
    try:
        # 发送 HTTP 请求获取图片内容
        response = requests.get(url)
        # 检查请求是否成功
        response.raise_for_status()
        # 将响应内容转换为字节流
        image_bytes = BytesIO(response.content)
        # 打开图片
        image = Image.open(image_bytes)
        # 获取图片的宽度和高度
        width, height = image.size
        return width, height
    except requests.RequestException as e:
        print(f"请求图片时出错: {e}")
    except Exception as e:
        print(f"处理图片时出错: {e}")
    return 0, 0


def encode_image(image_path):
    """
    本地图片转base64
    """
    with open(image_path, "rb") as f:
        image_bytes = f.read()
        base64_string = base64.b64encode(image_bytes).decode('utf-8')

    return base64_string


def imgurl_to_base64(url):
    """
    网络图片转base64
    """
    try:
        # 发送请求获取图片内容
        response = requests.get(url)
        # 检查请求是否成功
        response.raise_for_status()
        # 获取图片的二进制数据
        image_data = response.content
        # 将二进制数据转换为 Base64 编码
        base64_encoded = base64.b64encode(image_data).decode('utf-8')
        return base64_encoded
    except requests.RequestException as e:
        print(f"请求图片时出错: {e}")
    except Exception as e:
        print(f"处理图片时出错: {e}")
    return ""
