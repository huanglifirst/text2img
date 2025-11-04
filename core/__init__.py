from core.core import load_config
from core.database import SqlRunner,AsyncSqlRunner,RedisRunner,AsyncRedisRunner,YouDaoTrans,HuaWeiObs

config = load_config("./config/main_config.yml")

sql_runner = SqlRunner(config['MYSQL'])
redis_runner = RedisRunner(**config['REDIS'])
asql_runner = AsyncSqlRunner(config['MYSQL'])
aredis_runner = AsyncRedisRunner(**config['REDIS'])
hwobs = HuaWeiObs(config['OBS'])
youdao = YouDaoTrans(config['YOUDAO'])