"""
get_ai_style_1020.py
--------------------
读取 ./config/main_config.yml → 查询 ai_style WHERE id = 1020 → 输出 ,<lora:{title}:{infos}>
"""

from pathlib import Path
from typing import Any, Dict

import pymysql
import yaml


# ---------- 1. 读取配置 ----------
def load_config(path: str | Path = "./config/main_config.yml") -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    # 兼容外层再包一层 MYSQL 的写法
    return raw["MYSQL"] if "charset" in raw.get("MYSQL", {}) else raw["MYSQL"]["MYSQL"]


# ---------- 2. 建立连接 ----------
def get_conn(cfg: Dict[str, Any]):
    return pymysql.connect(
        host=cfg["host"],
        port=cfg.get("port", 3306),
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
        charset=cfg.get("charset", "utf8mb4"),
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=cfg.get("connect_timeout", 5),
    )


# ---------- 3. 主流程 ----------
def main(style_id: int = 781) -> None:
    cfg = load_config()
    conn = get_conn(cfg)

    try:
        with conn.cursor() as cur:
            # 使用占位符 (%s) 进行参数化，防止 SQL 注入
            sql = "SELECT title_en, infos_en FROM ai_style WHERE id = %s AND is_del = 0"
            cur.execute(sql, (style_id,))
            row = cur.fetchone()

            if not row:
                print(f"⚠️ 未找到 id = {style_id} 的记录")
                return

            title = row["title_en"]
            infos = row["infos_en"] or ""      # 防止 NULL
            if infos:
                print(f",<lora:{title}:{infos}>")
            else:
                print(f",<lora:{title}>")

    finally:
        conn.close()


if __name__ == "__main__":
    from core import asql_runner
    import asyncio

    result = asyncio.run(asql_runner.read_data("SELECT title_en, infos_en FROM ai_style WHERE id = 13 AND is_del = 0 limit 10"))
    print(result)
