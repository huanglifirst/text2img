# coding:utf-8
from __future__ import print_function

from volcengine.visual.VisualService import VisualService
import time

if __name__ == '__main__':
    visual_service = VisualService()

    # call below method if you don't set ak and sk in $HOME/.volc/config
    visual_service.set_ak('AKLTY2E5YzYwOTY1MjhjNDFiZTllNDM4M2E5YTVmYWJjMjI')
    visual_service.set_sk('WmpFelltWTBOVE16TTJZNE5HUmpabUptT1dZeVlqTXpOV000WXpJNE56Zw==')
    
    # 请求Body(查看接口文档请求参数-请求示例，将请求参数内容复制到此)
    form = {
    "req_key": "high_aes_general_v21_L",
    "prompt": "北方有佳人，绝世而独立，一顾倾人城，再顾倾人国。",
    "model_version": "general_v2.1_L",
    "req_schedule_conf": "general_v20_9B_pe",
    "llm_seed": -1,
    "seed": -1,
    "scale": 3.5,
    "ddim_steps": 25,
    "width": 512,
    "height": 512,
    "use_pre_llm": False,
    "use_sr": True,
    "return_url": False,
    #'task_id': 'test',
    "logo_info": {
        "add_logo": False,
        "position": 0,
        "language": 0,
        "opacity": 0.3,
        "logo_text_content": "这里是明水印内容"
    }
}
    res=visual_service.cv_sync2async_submit_task(form)
    print(res)
    resp = visual_service.cv_sync2async_get_result({'req_key':form['req_key'],'task_id':res['data']['task_id']})

    while len(resp['data']['binary_data_base64'])==0:
        resp = visual_service.cv_sync2async_get_result({'req_key':form['req_key'],'task_id':res['data']['task_id']})
        print(resp)
        time.sleep(0.5)

    #while True:
        
    # visual_service.cv_submit_task
    # print(resp)
    print(len(resp['data']['binary_data_base64']))