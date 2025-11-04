"""
数据库操作类
1.mysql
2.redis
"""
import pymysql
import redis
import sys
import warnings
import aiomysql
import aioredis
import sys
import base64
import time
import requests
from datetime import datetime
from obs import ObsClient
import uuid
import json
from contextlib import contextmanager

class SqlRunner:
    """"
    mysql数据库操作类,包含如下操作
    1.从数据库读取数据
    2.执行sql语句

    注意：你不需要在实例化后调用connect_mysql方法，因为在执行sql语句时会自动连接数据库
    并且所有操作都是用的时候才连，不用的时候就会自动关闭连接
    """
    def __init__(self, sql_cfg):
        """
        初始化数据库连接
        
        param sql_cfg: 数据库配置
        """
        self.config = sql_cfg
        self.connection = None

    def connect_mysql(self):
        #连接数据库
        self.connection = pymysql.connect(**self.config)

    def check(self):
        """
        检查数据库连接是否正常，如果不正常则重新连接
        
        此方法在执行sql操作前自动调用
        """
        if not self.connection or not self.connection.open:
            self.connect_mysql()

    def read_data(self,sql,data_type = None):
        """
        从数据库读取数据

        param sql: 查询sql语句
        注意：遇到错误的时候并不会终止程序，而是会返回None
        """
        self.check()
        data = None

        try:
            with self.connection.cursor(data_type) as cursor:
                cursor.execute(sql)
                #data = cursor.fetchall()
                data = cursor.fetchone()
                print("$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$")
                print(data)
                print("$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$$")
        except Exception as e:
            warnings.warn(f'unexpected error in read sql {sql}:{e}')
            # sys.exit()

        finally:
            self.connection.close()

        return data

    def run_sql(self, sql, val=None):
        """
        执行sql语句
        
        param sql: sql语句
        param val: sql语句中的参数
        注意：遇到错误的时候并不会终止程序，而是【抛出警告】
        """
        state = ''
        self.check()
        #提交数据库事务
        try:
            with self.connection.cursor() as cursor:
                if val is not None:
                    cursor.execute(sql, val)
                else:
                    cursor.execute(sql)

            self.connection.commit()

        except Exception as e:
            warnings.warn(f'unexpected error in run sql {sql}:{e}')
            state = str(e)

        finally:
            self.connection.close()

        return state

    def close_sql(self):
        self.connection.close()

class RedisRunner:
    def __init__(self, host='localhost', port=6379, db=0, decode_responses=True):
        """
        初始化 RedisRunner 实例。
        
        :param host: Redis 服务器地址，默认为 'localhost'
        :param port: Redis 服务器端口，默认为 6379
        :param db: 使用的数据库编号，默认为 0
        :param decode_responses: 是否将返回值解码为字符串，默认为 True
        """
        self.client = redis.Redis(
            host=host,
            port=port,
            db=db,
            decode_responses=decode_responses
        )

    def set_hash_field(self, key, field, value):
        """
        设置哈希字段的值。
        
        :param key: 哈希键名
        :param field: 字段名
        :param value: 字段值
        :return: 如果字段是新创建的返回 1，如果字段已存在并更新值返回 0
        """
        return self.client.hset(key, field, value)

    def get_hash_field(self, key, field):
        """
        获取哈希字段的值。
        
        :param key: 哈希键名
        :param field: 字段名
        :return: 字段值（如果字段不存在则返回 None）
        """
        return self.client.hget(key, field)

    def delete_hash_field(self, key, field):
        """
        删除哈希中的指定字段。
        
        :param key: 哈希键名
        :param field: 字段名
        :return: 被删除字段的数量（0 或 1）
        """
        return self.client.hdel(key, field)

    def delete_hash(self, key):
        """
        删除整个哈希。
        
        :param key: 哈希键名
        :return: 如果键被成功删除返回 1，否则返回 0
        """
        return self.client.delete(key)

    def get_all_fields(self, key):
        """
        获取哈希中所有的字段和值。
        
        :param key: 哈希键名
        :return: 包含所有字段和值的字典（如果键不存在则返回空字典）
        """
        return self.client.hgetall(key)

    def get_all_field_names(self, key):
        """
        获取哈希中所有的字段名。
        
        :param key: 哈希键名
        :return: 包含所有字段名的列表（如果键不存在则返回空列表）
        """
        return self.client.hkeys(key)

    def get_all_field_values(self, key):
        """
        获取哈希中所有的字段值。
        
        :param key: 哈希键名
        :return: 包含所有字段值的列表（如果键不存在则返回空列表）
        """
        return self.client.hvals(key)

    def get_field_count(self, key):
        """
        获取哈希中字段的数量。
        
        :param key: 哈希键名
        :return: 字段数量（如果键不存在则返回 0）
        """
        return self.client.hlen(key)

    def field_exists(self, key, field):
        """
        检查哈希中是否存在指定字段。
        
        :param key: 哈希键名
        :param field: 字段名
        :return: 如果字段存在返回 1，否则返回 0
        """
        return self.client.hexists(key, field)

    def set_multiple_fields(self, key, mapping):
        """
        批量设置哈希字段的值。
        
        :param key: 哈希键名
        :param mapping: 字段-值的字典
        :return: 成功设置的字段数量
        """
        return self.client.hset(key, mapping=mapping)

class AsyncSqlRunner:
    """
    异步 MySQL 数据库操作类，包含以下操作：
    1. 从数据库读取数据
    2. 执行 SQL 语句

    注意：每次操作都会动态创建连接，并在操作完成后立即关闭连接。
    """

    def __init__(self, sql_cfg):
        """
        初始化数据库连接配置

        :param sql_cfg: 数据库配置
        """
        self.config = sql_cfg

    async def connect_mysql(self):
        """
        创建单个 MySQL 连接
        """
        return await aiomysql.connect(**self.config)

    async def read_data(self, sql, data_type = None):
        """
        aiomysql.DictCursor
        从数据库读取数据
        :param sql: 查询 SQL 语句
        :return: 查询结果（如果出错返回 None）
        """
        connection = await self.connect_mysql()
        data = None

        try:
            if data_type is not None:
                async with connection.cursor(data_type) as cursor:
                    await cursor.execute(sql)
                    data = await cursor.fetchall()
            else:
                async with connection.cursor() as cursor:
                    await cursor.execute(sql)
                    data = await cursor.fetchall()

        except Exception as e:
            warnings.warn(f"unexpected error in read sql {sql}: {e}")
            # sys.exit()

        finally:
            connection.close()

        return data

    async def run_sql(self, sql, val=None):
        """
        执行 SQL 语句

        :param sql: SQL 语句
        :param val: SQL 语句中的参数
        注意：遇到错误的时候并不会终止程序，而是【抛出警告】
        """
        state = ''
        connection = await self.connect_mysql()

        try:
            async with connection.cursor() as cursor:
                if val is not None:
                    await cursor.execute(sql, val)
                else:
                    await cursor.execute(sql)

            await connection.commit()

        except Exception as e:
            warnings.warn(f"unexpected error in run sql {sql}: {e}")
            state = str(e)

        finally:
            connection.close()

        return state

class AsyncRedisRunner:
    def __init__(self, host='localhost', port=6379, db=0, decode_responses=True):
        """
        初始化 RedisRunner 实例。

        :param host: Redis 服务器地址，默认为 'localhost'
        :param port: Redis 服务器端口，默认为 6379
        :param db: 使用的数据库编号，默认为 0
        :param decode_responses: 是否将返回值解码为字符串，默认为 True
        """
        self.host = host
        self.port = port
        self.db = db
        self.decode_responses = decode_responses
        self.client = None

    async def connect_redis(self):
        """
        创建 Redis 连接
        """
        self.client = await aioredis.from_url(
            f"redis://{self.host}:{self.port}/{self.db}",
            decode_responses=self.decode_responses
        )

    async def close_redis(self):
        """
        关闭 Redis 连接
        """
        if self.client:
            await self.client.close()

    async def ensure_connection(self):
        """
        确保 Redis 连接已建立
        """
        if not self.client:
            await self.connect_redis()

    async def set_hash_field(self, key, field, value):
        """
        设置哈希字段的值。

        :param key: 哈希键名
        :param field: 字段名
        :param value: 字段值
        :return: 如果字段是新创建的返回 1，如果字段已存在并更新值返回 0
        """
        await self.ensure_connection()
        return await self.client.hset(key, field, value)

    async def get_hash_field(self, key, field):
        """
        获取哈希字段的值。

        :param key: 哈希键名
        :param field: 字段名
        :return: 字段值（如果字段不存在则返回 None）
        """
        await self.ensure_connection()
        return await self.client.hget(key, field)

    async def delete_hash_field(self, key, field):
        """
        删除哈希中的指定字段。

        :param key: 哈希键名
        :param field: 字段名
        :return: 被删除字段的数量（0 或 1）
        """
        await self.ensure_connection()
        return await self.client.hdel(key, field)

    async def delete_hash(self, key):
        """
        删除整个哈希。

        :param key: 哈希键名
        :return: 如果键被成功删除返回 1，否则返回 0
        """
        await self.ensure_connection()
        return await self.client.delete(key)

    async def get_all_fields(self, key):
        """
        获取哈希中所有的字段和值。

        :param key: 哈希键名
        :return: 包含所有字段和值的字典（如果键不存在则返回空字典）
        """
        await self.ensure_connection()
        return await self.client.hgetall(key)

    async def get_all_field_names(self, key):
        """
        获取哈希中所有的字段名。

        :param key: 哈希键名
        :return: 包含所有字段名的列表（如果键不存在则返回空列表）
        """
        await self.ensure_connection()
        return await self.client.hkeys(key)

    async def get_all_field_values(self, key):
        """
        获取哈希中所有的字段值。

        :param key: 哈希键名
        :return: 包含所有字段值的列表（如果键不存在则返回空列表）
        """
        await self.ensure_connection()
        return await self.client.hvals(key)

    async def get_field_count(self, key):
        """
        获取哈希中字段的数量。

        :param key: 哈希键名
        :return: 字段数量（如果键不存在则返回 0）
        """
        await self.ensure_connection()
        return await self.client.hlen(key)

    async def field_exists(self, key, field):
        """
        检查哈希中是否存在指定字段。

        :param key: 哈希键名
        :param field: 字段名
        :return: 如果字段存在返回 1，否则返回 0
        """
        await self.ensure_connection()
        return await self.client.hexists(key, field)

    async def set_multiple_fields(self, key, mapping):
        """
        批量设置哈希字段的值。

        :param key: 哈希键名
        :param mapping: 字段-值的字典
        :return: 成功设置的字段数量
        """
        await self.ensure_connection()
        return await self.client.hset(key, mapping=mapping)
    
class HuaWeiObs:
    """
    华为OBS 数据库操作类
    """
    def __init__(self, config):
        self.ak = config.get('ak', "KZYEBV7GLT57S2SSKCXL")
        self.sk = config.get('sk', "Zy9SqTEJWsZxFrIn4PVUEGMpDHsIi7zVzBYHnFFQ")
        self.server = config.get('server', "https://obs.cn-south-1.myhuaweicloud.com")
        self.objectKey = config.get('objectKey', "obs-ai-file")
        self.url = config.get('url', "https://aiimg.justeasy.cn/")
        self.path = config.get('path', 'newai/user/')

        # 创建华为OBS实例
        self.obs_client = None

        self.msg = {
            "status": -200,
            "msg": "",
            "url": ""
        }

    @contextmanager
    def open_obs(self):
        client = ObsClient(access_key_id=self.ak,
                           secret_access_key=self.sk,
                           server=self.server)
        # client.putObject()
        try:
            self.obs_client = client
            yield client
        finally:
            self.obs_client = None
            client.close()

    def upload_img_base64(self,img_base64, image_format='png'): 
        """
            * Notes: 上传base64图片到华为OBS
            * User: cjs
            * Time: 2025/05/07
            *
            * img_base64: base64图片 / str
            
            ************************
            return: {
                "status": int,
                "msg": str,
                "url": str
            }
        """
        # 创建华为OBS实例
        self.msg.clear()
        try:
            # 移除可能存在的 Base64 数据前缀（如 data:image/jpeg;base64,）
            if img_base64.startswith('data:'):
                img_base64 = img_base64.split(',', 1)[1]

            # 获取当前时间
            current_time = (datetime.now()).strftime("%Y%m%d")

            # 文件
            object_key = f'{self.path}{current_time}/{str(uuid.uuid1()).replace("-","_")}.{image_format}'

            # 将 Base64 数据解码为二进制数据
            img_data = base64.b64decode(img_base64)

            # 上传二进制数据到 OBS
            with self.open_obs():
                resp = self.obs_client.putContent(bucketName=self.objectKey, objectKey=object_key, content=img_data)
            
            # 检查响应状态
            if resp.status < 300:
                self.msg["status"] = 200
                self.msg["msg"] = "成功"
                self.msg["url"] = f"{self.url}{object_key}"
            else:
                self.msg["status"] = -200
                self.msg["msg"] = f"上传失败：{resp.errorCode} - {resp.errorMessage}"
        except Exception as e:
            self.msg["status"] = -200
            self.msg["msg"] = f"上传异常：{str(e)}"

        return self.msg
    
    def upload_img_url(self,img_url):
        """
        * Notes: 上传网络图片到华为OBS
        * User: cjs
        * Time: 2025/05/07
        *
        * img_url: 网络图片 / str
        ************************
        return: {
            "status": int,
            "msg": str,
            "url": str
        }
        """
        self.msg.clear()
        try:
           
            # 下载网络图片
            response = requests.get(img_url)
            if response.status_code == 200:
                # 获取图片格式
                content_type = response.headers.get('Content-Type')
                if content_type and len(content_type.split('/')) == 2 and content_type.split('/')[0] == "image":
                    image_format= content_type.split('/')[1]
                    if image_format == 'jpeg':
                        image_format = 'jpg'
                    # 获取当前时间
                    current_time = (datetime.now()).strftime("%Y%m%d")

                    # 文件
                    object_key = f'{self.path}{current_time}/{str(uuid.uuid1()).replace("-","_")}.{image_format}'

                    # 图片数据
                    img_data = response.content
                    # 上传图片到 OBS
                    with self.open_obs():
                        resp = self.obs_client.putContent(bucketName = self.objectKey, objectKey=object_key, content=img_data)

                    # 检查响应状态
                    if resp.status < 300:
                        self.msg["status"] = 200
                        self.msg["msg"] = "成功"
                        self.msg["url"] = f"{self.url}{object_key}"
                    else:
                        self.msg["status"] = -200
                        self.msg["msg"] = f"上传失败：{resp.errorCode} - {resp.errorMessage}"
                else:
                    self.msg["status"] = -200
                    self.msg["msg"] = f"上传失败：解析网络图片类型失败({content_type})"
            else:
                self.msg["status"] = -200
                self.msg["msg"] = f"上传失败：获取网络图异常({response.status_code})"
        except Exception as e:
            self.msg["status"] = -200
            self.msg["msg"] = f"上传异常：{str(e)}"
        return self.msg

    def upload_file(self, content, image_format='png'):
        """
        将文件上传到华为云 OBS

        :param content: 文件read数据
        """
        self.msg.clear()

        if not content:
            return {"status": -200, "msg": "文件内容为空", 'url': ""}

        try:
            current_time = (datetime.now()).strftime("%Y%m%d")
            object_key = f'{self.path}{current_time}/{str(uuid.uuid1()).replace("-", "_")}.{image_format}'

            with self.open_obs():
                resp = self.obs_client.putContent(bucketName=self.objectKey, objectKey=object_key, content=content)

            # 检查响应状态
            if resp.status < 300:
                self.msg["status"] = 200
                self.msg["msg"] = "成功"
                self.msg["url"] = f"{self.url}{object_key}"
            else:
                self.msg["status"] = -200
                self.msg["msg"] = f"上传失败：{resp.errorCode} - {resp.errorMessage}"
        except Exception as e:
            self.msg["status"] = -200
            self.msg["msg"] = f"上传异常：{str(e)}"

        return self.msg

    def __del__(self):
        if self.obs_client is not None:
            self.obs_client.close()


class YouDaoTrans:
    """
    * Notes: 有道翻译操作类
    * User: cjs
    """
    def __init__(self, config):
        self.url = config.get('url', "https://data.justeasy.cn/home/translate/youdaotrans.php")
        self.sign = config.get('sign', "shsdaawewrf21pdfaassfasdfldsfga893ooihafnxadfjals")
        self.msg = {
            "status": int,
            "msg": str,
            "data": None
        }

    def get_translate(self, keyword, from_lang, to_lang):
        """
        * Notes: 获取有道翻译
        * User: cjs
        * Time: 2025/04/30
        **************
        * keyword: 要翻译的内容 / srt
        * from_lang: 原内容语言 / srt
        * to_lang: 目标语言 / srt
        """

        # 判断原内容是否有效
        if not keyword:
            self.msg["status"] = -200
            self.msg["msg"] = "内容不能为空"
        
        # 翻译json
        post_data = {
            'keyword': keyword,
            'from': from_lang,
            'to': to_lang,
            'sign': self.sign
        }
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'User-Agent':    'Mozilla/5.0',
            #'Referer':       'https://www.justeasy.cn/',
        }
        try:
            # 进行请求
            response = requests.post(
                self.url, 
                data=post_data,
                headers=headers)
            response.raise_for_status()
            transret = response.json()

            #判断是否成功
            if transret.get('status') == 200:
                self.msg["status"] = 200
                self.msg["msg"] = "成功"
                self.msg["data"] = transret.get('list', {}).get('translation', '')
            else:
                self.msg["status"] = -200
                self.msg["msg"] = "翻译失败"
        except requests.RequestException as e:
            self.msg["status"] = -200
            self.msg["msg"] = f"请求出错: {e}"
        except json.JSONDecodeError as e:
            print(f"解析 JSON 数据出错: {e}")
            self.msg["status"] = -200
            self.msg["msg"] = f"解析 JSON 数据出错: {e}"
        return self.msg