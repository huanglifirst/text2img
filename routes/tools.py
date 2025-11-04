from fastapi import APIRouter, Depends, status, Form, Request

from app import verify_api_key

from core.core import get_logger
from fastapi import File, UploadFile, HTTPException
import os
from core import hwobs, config

router = APIRouter()

# 实例化一个日志
logger = get_logger(__name__, config["logger_file"])


@router.post(
    "/upload_image",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def upload_image(
    file: UploadFile = File(...),
):
    if not file:
        raise HTTPException(status_code=400, detail="No file uploaded")

    content = await file.read()
    filename = file.filename

    return hwobs.upload_file(content, filename.split(".")[-1])