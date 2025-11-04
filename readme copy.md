# AI项目

## 一.项目架构

项目的目录架构如下：

```shell
|——| root \
|————| config 保存所有配置文件 \
|——————| main_config.yml 主配置文件 \
|————| core 工程基础代码 \
|——————| core.py 包含配置文件加载合并/日志/进程池代码
|——————| database.py 包含mysql，redis操作
|————| routes 路由包，其中每个py文件可以表示一组扩展路由 \
|————| app.py fastapi应用程序定义 \
|————| main.py 程序入口 
```

项目的大致做法如下：
- 1.所有api定义在routes库中
- 2.扩展新的路由只需修改routes库
- 3.数据持久化使用mysql数据，使用redis作为cache，保存用户目前可能访问的数据；其中mysql和redis操作基类都写在database.py中，如果需要更丰富的功能可以继承这两个基类

## 二.快速开始

### 1.配置文件
配置文件统一保存在config目录下，main_config.py是主配置文件，其他配置文件都是子配置文件，将子配置的路径包含主配置中的_BASE_参数中即可。

主配置文件说明：
```yaml 
_BASE_: [] # 子配置文件列表

logger_file: "logs/running.log" # 日志文件路径

fastapi: # fastapi参数
  api_host: 0.0.0.0 # 主机地址，只在测试的时候用到，实际部署通过命令行参数传递
  api_port: 8000 # 端口号，只在测试的时候用到，实际部署通过命令行参数传递
  root_path: "" # fastapi使用的路由根目录
  title: "建e网ai" # 标题
  description: "建e网ai项目api接口文档" # 文档描述
  api_key: null # 密匙
```

### 2.启动api服务

安装依赖：
```bash
pip install -r requirements.txt
```

使用startup.sh脚本启动api服务，首先需要给脚本文件添加权限
```bash
sudo chmod a+x startup.sh
```

一键启动api服务：
```bash
./startup.sh 0.0.0.0 8000 4
```
第一个参数为主机地址，第二个参数为端口号，第三个参数为指定的进程数。

### 3.开发者如何测试
2中启动api服务是对应的部署环境启动，开发者进行测试的时候使用如下命令启动api服务：
```shell
python main.py
```
演示如下：

<figure style="text-align: center;">
    <img src="./docs/test.png" alt="example">
</figure>

使用输出的[文档连接](http://localhost:8000/docs)即可看到文档界面，查看到当前路由文档。



## 三.扩展路由

在这一节中将演示如何使用配置文件和定义路由，注意：我们默认使用者拥有基本的fastapi使用经验

扩展路由的大致步骤如下:
- 1.定义当前路由对应的配置文件，并且将其包含在主配置文件中
- 2.在routes库下创建新的py文件，编写路由代码
- 3.在routes/__init__.py文件中include新路由，并且在mode_list中插入新路由，说明
- 4.在本文档第四章添加相应的文档

### 1.使用配置文件

#### (1).定义当前路由配置文件
首先需要在config目录下创建一个对应当前路由的配置为文件，这个配置文件中的内容主要保存当前路由需要使用的参数。比如说我当前需要定义一个text2image功能的路由，那么这个配置文件保存的就是text2image功能需要使用的参数。如下是一个示例
```yaml
text2image_2_1:
# 用户不可见参数
  req_key: 'high_aes_general_v21_L'
  model_version: general_v2.1_L
  return_url: false
  logo_info: # 用不用加水印不清楚，暂时不加
      add_logo: false
      position: 0
      language: 0
      opacity: 0.3
      logo_text_content: '设易科技'

# 用户可见参数
  prompt: null
  req_schedule_conf: general_v20_9B_pe
  llm_seed: -1
  seed: -1
  scale: 3.5
  ddim_steps: 25
  width: 512
  height: 512
  use_pre_llm: true
  use_sr: true
```

需要注意的是一般用户可修改参数部分才会暴露给用户，这部分参数可以根据request动态修改；需要考虑参数冲突问题，因此text2image配置中使用了text2image作为配置的作用域

#### (2).主配置文件include子配置
在主配置文件config/main_config.yml中_BASE_数组中添加当前子配置文件，代码如下：
```yaml
_BASE_: ['text2image_2_1.yml']
```

然后可以正常在路由代码中加载配置文件，并且使用配置文件的配置参数:
```python
from core.core import load_config

config=load_config("config/mian_config.yml")
print(config["text2image_2_1"])
```

### 2.添加路由

这个示例演示如何在ai项目新增路由

#### (1).在routes库中创建路由
首先我们需要在routes库中创建一个新的python文件，text2image_2_1.py。然后在这个python文件中写入路由功能代码：
```python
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
from pydantic import BaseModel,Field
from core.core import load_config, get_logger,save_base64_image,PoolExecutor
from core.database import AsyncSqlRunner,AsyncRedisRunner
from typing import Optional,Literal
import asyncio
from volcengine.visual.VisualService import VisualService
from datetime import datetime
import os 

class ModelInput(BaseModel):
    """
    输入数据模型
    """
    user_id : int
    req_key: Literal['high_aes_general_v21_L','high_aes_general_v20',
                    'high_aes_general_v20_L','high_aes_general_v14','high_aes',
                    't2i_xl_sft'] = 'high_aes_general_v21_L'
    prompt: str = ""
    req_schedule_conf: Literal['general_v20_9B_pe','general_v20_9B_rephraser'] = Field("general_v20_9B_pe",)
    llm_seed: int = Field(-1)
    seed: int = Field(-1)
    scale: float = Field(3.5,gt=1,lt=10)
    ddim_steps: int = Field(25,gt=1,lt=100)
    width: int = Field(512,gt=256,lt=768)
    height: int = Field(512,gt=256,lt=768)
    use_pre_llm: bool = Field(False)
    use_sr: bool = Field(False)

class ModelOutput(BaseModel):
    """
    输出数据模型
    """
    code: int
    msg: str
    image_url: str
    llm_prompt : Optional[str] = None


# 定义一个子路由
router = APIRouter()

# 加载配置文件
config = load_config("./config/main_config.yml")
# 实例化一个日志
logger = get_logger(__name__,config["logger_file"])

# 定义一个路由
@router.post(
    "/text2image_2_1",
    response_model=ModelOutput,# 返回数据模型
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def text2image_2_1(request : ModelInput):
    """
    通用文生图
    """
    now = datetime.now()
    now_formatted_time = now.strftime("%Y-%m-%d-%H-%M-%S")

    #参数检查
    if request.prompt == "":
        return ModelInput(code=400,msg="prompt不能为空",image_url="")
    
    # 实例化一个服务
    visual_service = VisualService()
    visual_service.set_ak(config["ak"])
    visual_service.set_sk(config["sk"])
    update_dict = request.model_dump()
    # 删除火山请求不需要的参数
    del update_dict['user_id']
    text2image_2_1_config = {**config['text2image_2_1'],**update_dict}

    # 请求
    submit_task = visual_service.cv_sync2async_submit_task(text2image_2_1_config)
    task_json={'req_key':text2image_2_1_config['req_key'],'task_id':submit_task['data']['task_id']}
    task_result = visual_service.cv_sync2async_get_result(form=task_json)

    # 最多轮询10s
    for i in range(20):
        await asyncio.sleep(0.5)
        task_result = visual_service.cv_sync2async_get_result(form=task_json)

        if len(task_result['data']['binary_data_base64'])>0:
            break

    if len(task_result['data']['binary_data_base64'])==0:
        return ModelInput(code=400,msg="timeout",image_url="")

    # 保存图片，在测试站保存在制定目录下拼接成url，这里示例暂时是本地路径
    image_path=f'./temp/{now_formatted_time}_temp.png'
    if not os.path.exists(os.path.dirname(image_path)):
        os.makedirs(os.path.dirname(image_path))
    await PoolExecutor.run(save_base64_image,task_result['data']['binary_data_base64'][0],image_path)
    
    # 将数据写进mysql和redis
    # mysql,redis怎么写暂时不知，写入需要商量
    # 这块功能后续需要做对应的修改
    # sql_runner = AsyncSqlRunner()
    # await sql_runner.run_sql('INSERT INTO `ai_logs` ',())
    # redis_runner = AsyncRedisRunner()
    # await redis_runner.set_hash_field(str(request.user_id),"text2image_2_1",image_path)

    return ModelOutput(code=200, msg=task_result['message'], image_url=image_path, llm_prompt=task_result['data']['resp_data'])
```

关于路由定义说明：
- io密集型任务定义为异步函数，fastapi会使用事件循环让多个用户请求并发执行
- cpu密集型任务定义为同步函数，fastapi会使用线程池执行该任务，fastapi底层ASGI服务器会启动多个线程处理

#### (2).include当前路由

我们的新建路由需要正常投入使用需要被fastapi app include，具体操作为在/routes/__init.py中添加如下两行代码：
```python
from routes.text2image_2_1 import router as text2image_2_1_router
main_router.include_router(text2image_2_1_router, prefix="/text2image", tags=["通用文生图2.1"])
```

然后在mode_list中写入当前路由和路由说明：
```python
mode_list = {
    "/text2image/text2image_2_1":"集合火山通用文生图2.1功能，文档地址：https://www.volcengine.com/docs/6791/1366783",
             }
```

然后我们就可以在[文档](http://localhost:8000/docs)中看到我们新增的路由文档了

<figure style="text-align: center;">
    <img src="./docs/example.png" alt="example">
</figure>

最后需要在下一章节添加路由相关文档

## 四.路由说明

### 1./text2image/text2image_2_1
- 该路由完整地址为：http://localhost:8000/text2image/text2image_2_1
- 该路由为post请求
- 该路由代码地址：routes/text2image_2_1.py
- 该路由主要功能为：执行文生图功能
- 该路由配置参数如下
- 
```yaml
text2image_2_1:
# 用户不可见参数
  # 具体模型
  req_key: 'high_aes_general_v21_L'
  # 模型版本
  model_version: general_v2.1_L
  # 是否返回图像url
  return_url: false
  logo_info: # 暂时不加水印
      add_logo: false
      position: 0
      language: 0
      opacity: 0.3
      logo_text_content: '设易科技'

# 用户可见参数
  # 提示词
  prompt: null
  # 调整策略
  req_schedule_conf: general_v20_9B_pe
  # 大模型随机种子
  llm_seed: -1
  # 文生图随机种子
  seed: -1
  # 文本影响程度
  scale: 3.5
  # ddim采样步数
  ddim_steps: 25
  # 生成图像宽高
  width: 512
  height: 512
  # 是否使用llm扩写提示词
  use_pre_llm: true
  # 是否进行图像超分
  use_sr: true
```

curl示例：
```curl
curl -X POST "http://127.0.0.1:8000/text2image/text2image_2_1" \
-H "Content-Type: application/json" \
-d '{
  "user_id": 123,
  "prompt": "一张星空图片",
  "req_schedule_conf": "general_v20_9B_pe",
  "llm_seed": -1,
  "seed": -1,
  "scale": 3.5,
  "ddim_steps": 25,
  "width": 512,
  "height": 512,
  "use_pre_llm": false,
  "use_sr": false
}'
```