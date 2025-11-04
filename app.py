"""
FastAPI应用程序
api_keyr认证
"""
import os.path as osp
import sys
from typing import Optional, Annotated, List, Union
from pydantic import BaseModel,Field

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security.http import HTTPAuthorizationCredentials, HTTPBearer
from core.core import load_config

# 加载主配置文件
config = load_config("./config/main_config.yml")
fastapi_config = config["fastapi"]

app = FastAPI(root_path=fastapi_config["root_path"],
              title=fastapi_config["title"],
              description=fastapi_config["description"],)
# 跨域中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# api_key认证
api_key = fastapi_config.get("api_key", None)
security = HTTPBearer(auto_error=False)

async def verify_api_key(auth: Annotated[Optional[HTTPAuthorizationCredentials], Depends(security)]):
    """井陉api_key认证"""
    if api_key and (auth is None or auth.credentials != api_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")