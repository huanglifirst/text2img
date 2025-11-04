#!/bin/bash

# 检查参数数量是否正确
if [ "$#" -ne 3 ]; then
    echo "Usage: $0 <host> <port> <workers>"
    exit 1
fi

# 读取传入的参数
HOST=$1
PORT=$2
WORKERS=$3

# 校验 port 是否为数字
if ! [[ "$PORT" =~ ^[0-9]+$ ]]; then
    echo "Error: Port must be a number."
    exit 1
fi

# 校验 workers 是否为正整数
if ! [[ "$WORKERS" =~ ^[1-9][0-9]*$ ]]; then
    echo "Error: Workers must be a positive integer."
    exit 1
fi

# 打印启动信息
echo "Starting uvicorn with:"
echo "  Host: $HOST"
echo "  Port: $PORT"
echo "  Workers: $WORKERS"

# 启动 uvicorn
uvicorn main:app --host "$HOST" --port "$PORT" --workers "$WORKERS"