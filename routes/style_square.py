from typing import List, Dict, Optional

import aiomysql
from fastapi import APIRouter, Depends, status, Request, Form, Path
from pydantic import BaseModel

from app import verify_api_key
from core import asql_runner  # AsyncSqlRunner 实例，用于执行异步 SQL
from core.core import load_config, get_logger

# 加载配置和日志
cfg = load_config("./config/main_config.yml")
logger = get_logger(__name__, cfg["logger_file"])

router = APIRouter()

"""
风格广场 (Style Square) 路由模块
包含以下路由：
- POST /style_square/list       : 获取风格列表
- POST /style_square/{style_id} : 获取单个风格详情
- POST /style_square/collected  : 查询用户对多个风格的收藏状态
- POST /style_square/my         : 获取用户发布和收藏的风格
- POST /style_square/getstyles  : 原项目getstyles接口
"""


# 数据模型定义
class StyleInfo(BaseModel):
    id: int
    title: str
    type: int
    title_en: str
    infos: str
    infos_en: str
    collect_num: int
    pics: str
    downpath: str
    uid: int
    sort: int
    addtime: int
    adduser: str
    log_id: str
    status: int
    is_public: int
    updatetime: int
    is_del: int
    recommend: int
    recommendtime: int
    model: int
    classify: int
    # —— 新增，Detail 接口中会用到 ——
    images: Optional[List[str]] = None
    is_collected: Optional[int] = None


class GetStylesItemFull(BaseModel):
    id: int
    title: str
    type: int
    title_en: str
    infos: str
    infos_en: str
    collect_num: int
    pics: str
    downpath: str
    uid: int
    sort: int
    addtime: int
    adduser: str
    log_id: str
    status: int
    is_public: int
    updatetime: int
    is_del: int
    recommend: int
    recommendtime: int
    model: int
    classify: int


class GetStylesResponse(BaseModel):
    status: int
    msg: str = ""
    success: bool = True
    list: List[GetStylesItemFull]


# 用于“我的风格列表”返回的模型 ——
class StyleListItem(BaseModel):
    id: int
    title: str
    classify: int
    uid: int
    collect_num: int
    recommend: int
    status: int
    is_public: int
    is_collected: int  # 0=未收藏, 1=已收藏


class GetStylesItem(BaseModel):
    id: int
    title: str
    infos: str
    infos_en: str
    pics: str


class StyleListResponse(BaseModel):
    status: int
    msg: str = ""
    list: List[StyleInfo] = []


class StyleDetailResponse(BaseModel):
    status: int
    msg: str = ""
    detail: Optional[StyleInfo] = None


class CollectedStatusResponse(BaseModel):
    status: int
    msg: str = ""
    list: Dict[int, int] = {}  # {style_id: 0或1}


class MyStylesResponse(BaseModel):
    status: int
    msg: str = ""
    list: List[StyleListItem] = []


class GetStylesResponse(BaseModel):
    status: int
    list: List[GetStylesItem]
    suggest_json: List[str]


@router.post(
    "/list",
    response_model=StyleListResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def get_style_list(
        request: Request,
        uid: int = Form(2209440, description="用户ID，默认2209440"),
        page: int = Form(1, ge=1, description="页码，从1开始"),
        page_size: int = Form(20, ge=1, le=100, description="每页条数，最大100"),
        keyword: Optional[str] = Form(None, description="标题关键字筛选"),
        recommend: Optional[int] = Form(0, description="是否只看推荐: 1=是，0=否"),
        classify: Optional[int] = Form(0, description="分类ID筛选"),
        collect: Optional[int] = Form(0, description="是否只看已收藏: 1=是，0=否"),
):
    """
    分页获取风格列表
    1. 验证登录 (collect=1 时必须传入有效 uid)
    2. 拼接 SQL 条件：status=1、is_del=0、is_public=1
       - collect: 只查询该用户收藏的风格
       - classify: 按分类过滤
       - recommend: 按推荐过滤并排序
       - keyword: 模糊匹配标题
    3. 分页排序：优先推荐时间或 ID 降序
    4. 返回 StyleInfo 列表
    """
    # 支持 JSON 请求体
    content_type = request.headers.get("Content-Type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        uid = body.get("uid", uid)
        page = body.get("page", page)
        page_size = body.get("page_size", page_size)
        keyword = body.get("keyword", keyword)
        recommend = body.get("recommend", recommend)
        classify = body.get("classify", classify)
        collect = body.get("collect", collect)

    if collect and not uid:
        # 如果要查收藏，但没登录，则返回未登录错误
        return StyleListResponse(status=-201, msg="请先登录", list=[])

    try:
        # ---------- 基础 SQL ----------
        sql = "SELECT * FROM justeasy_ai.ai_style WHERE status=1 AND is_del=0 AND is_public=1"

        # 收藏筛选
        if collect:
            sql += (
                f" AND id IN ("
                f"SELECT style_id FROM justeasy_ai.ai_style_collect_extend "
                f"WHERE uid={uid} AND is_del=0)"
            )

        # 分类筛选
        if classify:
            sql += f" AND classify={classify}"

        # 推荐筛选及排序
        if recommend:
            sql += f" AND recommend={recommend}"
            order_by = "recommendtime DESC"
        else:
            order_by = "id DESC"

        # 关键字模糊搜索，防注入处理
        if keyword:
            kw = keyword.replace("'", "''")
            sql += f" AND title LIKE '%{kw}%'"

        # 分页
        offset = (page - 1) * page_size
        sql += f" ORDER BY {order_by} LIMIT {page_size} OFFSET {offset}"

        # 执行查询
        rows = await asql_runner.read_data(sql, aiomysql.DictCursor) or []

        # ---------- 映射结果到 StyleInfo ----------
        result = []
        for r in rows:
            info = StyleInfo(
                id=r["id"],
                title=r["title"],
                type=r["type"],
                title_en=r["title_en"],
                infos=r["infos"],
                infos_en=r["infos_en"],
                collect_num=r["collect_num"],
                pics=r["pics"],
                downpath=r["downpath"],
                uid=r["uid"],
                sort=r["sort"],
                addtime=r["addtime"],
                adduser=r["adduser"],
                log_id=r["log_id"],
                status=r["status"],
                is_public=r["is_public"],
                updatetime=r["updatetime"],
                is_del=r["is_del"],
                recommend=r["recommend"],
                recommendtime=r["recommendtime"],
                model=r["model"],
                classify=r["classify"],
            )
            result.append(info)

        return StyleListResponse(status=200, msg="success", list=result)

    except Exception as e:
        logger.exception(f"获取风格列表失败: {e}")
        return StyleListResponse(status=-200, msg="获取风格列表失败", list=[])


@router.post(
    "/detail/{style_id}",
    response_model=StyleDetailResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def get_style_detail(
        request: Request,
        style_id: int = Path(..., description="风格ID"),
        uid: int = Form(2209440, description="用户ID，默认2209440"),
):
    """
    获取单个风格详情
    步骤：
    1. 检查 style_id 参数合法性
    2. 查询风格基本信息 (必须审核通过且不删除)
    3. 校验私有风格访问权限
    4. 查询所有样式图片 (ai_style_pics 表)
    5. 查询当前用户的收藏状态
    """
    # 支持 JSON 请求体
    if "application/json" in request.headers.get("Content-Type", ""):
        try:
            body = await request.json()
        except Exception:
            body = {}
        uid = body.get("uid", uid)

    if style_id <= 0:
        return StyleDetailResponse(status=-200, msg="缺少风格ID", detail=None)

    try:
        # 1. 获取风格基本信息
        sql = (
            f"SELECT * FROM justeasy_ai.ai_style "
            f"WHERE is_del=0 AND status=1 AND id={style_id}"
        )
        rows = await asql_runner.read_data(sql, aiomysql.DictCursor) or []
        if not rows:
            return StyleDetailResponse(status=-200, msg="风格不存在或未审核", detail=None)
        row = rows[0]

        # 2. 私有风格权限校验
        if row["is_public"] == 0 and row["uid"] != uid:
            return StyleDetailResponse(status=-200, msg="该风格未对外开放", detail=None)

        # 3. 构建返回对象（这里只填 ai_style 表中的字段）
        detail = StyleInfo(
            id=row["id"],
            title=row["title"],
            type=row["type"],
            title_en=row["title_en"],
            infos=row["infos"],
            infos_en=row["infos_en"],
            collect_num=row["collect_num"],
            pics=row["pics"],
            downpath=row["downpath"],
            uid=row["uid"],
            sort=row["sort"],
            addtime=row["addtime"],
            adduser=row["adduser"],
            log_id=row["log_id"],
            status=row["status"],
            is_public=row["is_public"],
            updatetime=row["updatetime"],
            is_del=row["is_del"],
            recommend=row["recommend"],
            recommendtime=row["recommendtime"],
            model=row["model"],
            classify=row["classify"],
        )

        # 4. 查询风格图片列表
        pic_sql = (
            f"SELECT pic FROM justeasy_ai.ai_style_pics "
            f"WHERE is_del=0 AND styleid={style_id}"
        )
        pics = await asql_runner.read_data(pic_sql, aiomysql.DictCursor) or []
        base_url = cfg.get("OBS", {}).get("url", "")
        # 假设 StyleInfo 里有个属性 images: List[str]，如果没有可改成直接返回 pics 字段
        detail.images = [
            (base_url + p["pic"]) if base_url else p["pic"]
            for p in pics
            if p.get("pic")
        ]

        # 5. 查询收藏状态
        col_sql = (
            "SELECT a.style_id "
            "FROM justeasy_ai.ai_style_collect_extend a "
            "JOIN justeasy_ai.ai_style_collect b ON a.collect_id = b.id "
            f"WHERE a.uid = {uid} AND a.style_id = {style_id} "
            "AND a.is_del = 0 AND b.is_del = 0"
        )
        cresc = await asql_runner.read_data(col_sql, aiomysql.DictCursor) or []
        detail.is_collected = 1 if cresc else 0

        return StyleDetailResponse(status=200, msg="success", detail=detail)

    except Exception as e:
        logger.exception(f"获取风格详情失败: {e}")
        return StyleDetailResponse(status=-200, msg="获取风格详情失败", detail=None)


@router.post(
    "/collected",
    response_model=CollectedStatusResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def check_collected_status(
        request: Request,
        style_ids: str = Form(..., description="风格ID列表，逗号分隔"),
        uid: int = Form(2209440, description="用户ID，默认2209440"),
):
    """
    批量查询用户对指定风格的收藏状态
    """
    # 支持 JSON 请求体
    content_type = request.headers.get("Content-Type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        style_ids = body.get("style_ids", style_ids)
        uid = body.get("uid", uid)

    if not style_ids:
        return CollectedStatusResponse(status=-200, msg="缺少参数", list={})

    try:
        ids = ",".join(str(int(x)) for x in style_ids.split(",") if x)
    except ValueError:
        return CollectedStatusResponse(status=-200, msg="参数错误", list={})

    try:
        sql = (
            "SELECT a.style_id FROM justeasy_ai.ai_style_collect_extend a "
            "JOIN justeasy_ai.ai_style_collect b ON a.collect_id=b.id "
            f"WHERE a.uid={uid} AND a.is_del=0 AND b.is_del=0 "
            f"AND a.style_id IN ({ids})"
        )
        rows = await asql_runner.read_data(sql, aiomysql.DictCursor) or []
        coll_set = {r["style_id"] for r in rows}
        result = {sid: (1 if sid in coll_set else 0) for sid in map(int, ids.split(","))}
        return CollectedStatusResponse(status=200, msg="success", list=result)

    except Exception as e:
        logger.exception(f"收藏状态查询失败: {e}")
        return CollectedStatusResponse(status=-200, msg="查询失败", list={})


@router.post(
    "/my",
    response_model=MyStylesResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def get_my_styles(
        request: Request,
        keyword: Optional[str] = Form(None, description="标题关键字筛选"),
        uid: int = Form(2209440, description="用户ID，默认2209440"),
):
    """
    获取当前用户的风格列表，包括：
    1. 用户发布的所有风格
    2. 用户收藏的所有风格（去重）
    支持按标题关键字筛选
    """
    # 支持 JSON 请求体
    if "application/json" in request.headers.get("Content-Type", ""):
        try:
            body = await request.json()
        except Exception:
            body = {}
        keyword = body.get("keyword", keyword)
        uid = body.get("uid", uid)

    try:
        # —— 1. 查询我发布的风格 ——
        sql_my = (
            f"SELECT id,title,classify,uid,collect_num,recommend,status,is_public "
            f"FROM justeasy_ai.ai_style "
            f"WHERE is_del=0 AND uid={uid} AND is_public=1 AND status=1"
        )
        if keyword:
            kw = keyword.replace("'", "''")
            sql_my += f" AND title LIKE '%{kw}%'"
        sql_my += " ORDER BY sort DESC, id DESC"
        my_rows = await asql_runner.read_data(sql_my, aiomysql.DictCursor) or []

        # 构造初始结果
        result: List[StyleListItem] = [
            StyleListItem(
                id=r["id"],
                title=r["title"],
                classify=r["classify"],
                uid=r["uid"],
                collect_num=r["collect_num"],
                recommend=r["recommend"],
                status=r["status"],
                is_public=r["is_public"],
                is_collected=0,
            )
            for r in my_rows
        ]

        # 用于去重
        existing_ids = {item.id for item in result}

        # —— 2. 查询我收藏的风格 ——
        sql_fav = (
            "SELECT c.id,c.title,c.classify,c.uid,c.collect_num,"
            "c.recommend,c.status,c.is_public "
            "FROM justeasy_ai.ai_style_collect_extend a "
            "JOIN justeasy_ai.ai_style_collect b ON a.collect_id=b.id "
            "JOIN justeasy_ai.ai_style c ON a.style_id=c.id "
            f"WHERE a.uid={uid} AND a.is_del=0 AND b.is_del=0 "
            "AND c.is_del=0 AND c.status=1 AND c.is_public=1"
        )
        if keyword:
            sql_fav += f" AND c.title LIKE '%{kw}%'"
        sql_fav += " ORDER BY c.sort DESC, c.id DESC"
        fav_rows = await asql_runner.read_data(sql_fav, aiomysql.DictCursor) or []

        # 合并并标记 is_collected=1
        for r in fav_rows:
            sid = r["id"]
            if sid not in existing_ids:
                existing_ids.add(sid)
                result.append(
                    StyleListItem(
                        id=sid,
                        title=r["title"],
                        classify=r["classify"],
                        uid=r["uid"],
                        collect_num=r["collect_num"],
                        recommend=r["recommend"],
                        status=r["status"],
                        is_public=r["is_public"],
                        is_collected=1,
                    )
                )

        return MyStylesResponse(status=200, msg="success", list=result)

    except Exception as e:
        logger.exception(f"获取我的风格列表失败: {e}")
        return MyStylesResponse(status=-200, msg="获取我的风格列表失败", list=[])


@router.post(
    "/getstyles",
    response_model=GetStylesResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def getstyles(
        request: Request,
        classify: int = Form(..., description="分类ID，99999 时表示我的收藏+我的上传"),
        index: int = Form(..., description="模型类型，对应 PHP 中的 index"),
        styleid: Optional[int] = Form(None, description="需要置顶的风格 ID"),
        page: int = Form(1, ge=1, description="当 classify=99999 时，收藏分页页码"),
        uid: int = Form(2209440, description="用户 ID，默认 2209440"),
):
    """
    兼容原 PHP getstyles()：
    - classify=99999 时：返回“我的收藏” + “我上传的”两部分
    - classify!=99999 时：返回“官方(type=1)” + “个人(type=2)”并支持 styleid 置顶
    """
    # 支持 JSON 请求
    if "application/json" in request.headers.get("Content-Type", ""):
        try:
            body = await request.json()
        except:
            body = {}
        classify = body.get("classify", classify)
        index = body.get("index", index)
        styleid = body.get("styleid", styleid)
        page = body.get("page", page)
        uid = body.get("uid", uid)

    data: List[Dict] = []
    base_url = cfg.get("OBS", {}).get("url", "https://small.justeasy.cn/")

    # —— 分支 A：我的收藏 + 我的上传 ——
    if classify == 99999:
        # 1. 我的收藏
        fav_ids_rows = await asql_runner.read_data(
            f"SELECT style_id FROM justeasy_ai.ai_style_collect_extend "
            f"WHERE uid={uid} AND is_del=0",
            aiomysql.DictCursor
        ) or []
        fav_ids = [r["style_id"] for r in fav_ids_rows]
        pagesize = 100
        if fav_ids:
            ids = ",".join(map(str, fav_ids))
            offset = (page - 1) * pagesize
            fav_items = await asql_runner.read_data(
                ("SELECT id,title,infos,infos_en,pics FROM justeasy_ai.ai_style "
                 f"WHERE status=1 AND is_del=0 AND is_public=1 AND model={index} "
                 f"AND id IN ({ids}) "
                 f"ORDER BY id DESC LIMIT {pagesize} OFFSET {offset}"),
                aiomysql.DictCursor
            ) or []
            data.extend(fav_items)

        # 2. 我的上传
        exclude = ""
        if data:
            seen = ",".join(str(r["id"]) for r in data)
            exclude = f" AND id NOT IN ({seen})"
        self_items = await asql_runner.read_data(
            ("SELECT id,title,infos,infos_en,pics FROM justeasy_ai.ai_style "
             f"WHERE status=1 AND is_del=0 AND model={index} AND uid={uid}"
             f"{exclude} ORDER BY id DESC"),
            aiomysql.DictCursor
        ) or []
        data.extend(self_items)

    # —— 分支 B：官方 + 个人，并支持 styleid 置顶 ——
    else:
        # 官方 (type=1)
        off_items = await asql_runner.read_data(
            ("SELECT id,title,infos,infos_en,pics FROM justeasy_ai.ai_style "
             f"WHERE classify={classify} AND model={index} AND is_del=0 AND id>11 "
             "AND status=1 AND is_public=1 AND type=1 "
             "ORDER BY sort ASC,id DESC LIMIT 20"),
            aiomysql.DictCursor
        ) or []
        data.extend(off_items)

        # 个人 (type=2)
        per_items = await asql_runner.read_data(
            ("SELECT id,title,infos,infos_en,pics FROM justeasy_ai.ai_style "
             f"WHERE classify={classify} AND model={index} AND is_del=0 "
             "AND status=1 AND is_public=1 AND type=2 "
             f"AND uid={uid} ORDER BY sort ASC,id DESC LIMIT 20"),
            aiomysql.DictCursor
        ) or []
        data.extend(per_items)

        # styleid 置顶逻辑
        if styleid:
            # 如果已在 data 中，提到最前面
            for i, r in enumerate(data):
                if r["id"] == styleid:
                    top = data.pop(i)
                    data.insert(0, top)
                    break
            else:
                # 否则额外查一条并插入
                one = await asql_runner.read_data(
                    ("SELECT id,title,infos,infos_en,pics FROM justeasy_ai.ai_style "
                     f"WHERE id={styleid} AND is_del=0 AND status=1 "
                     f"AND classify={classify} AND model={index} "
                     f"AND (is_public=1 OR uid={uid}) LIMIT 1"),
                    aiomysql.DictCursor
                ) or []
                if one:
                    data.insert(0, one[0])

    # —— 最后：拼接 pics URL & 构建 suggest_json ——
    suggest = []
    for r in data:
        r["pics"] = base_url + r.get("pics", "")
        suggest.append(r.get("infos", ""))

    # 返回
    return GetStylesResponse(
        status=200,
        list=[GetStylesItem(**r) for r in data],
        suggest_json=suggest
    )


@router.post(
    "/getstyles",
    response_model=GetStylesResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def getstyles(
        request: Request,
        classify: int = Form(..., description="分类ID，99999 表示我的收藏+上传"),
        index: int = Form(..., description="模型类型，对应 PHP 中的 index"),
        styleid: int = Form(None, description="置顶风格 ID，可选"),
        page: int = Form(1, ge=1, description="classify=99999 时的页码"),
        uid: int = Form(2209440, description="用户 ID，默认 2209440"),
):
    # 支持 JSON body
    if "application/json" in request.headers.get("Content-Type", ""):
        body = await request.json() or {}
        classify = body.get("classify", classify)
        index = body.get("index", index)
        styleid = body.get("styleid", styleid)
        page = body.get("page", page)
        uid = body.get("uid", uid)

    data = []
    base_url = cfg.get("OBS", {}).get("url", "https://small.justeasy.cn/")

    # 分支 A：我的收藏 + 我的上传
    if classify == 99999:
        # 我的收藏
        fav_rows = await asql_runner.read_data(
            f"SELECT style_id FROM justeasy_ai.ai_style_collect_extend "
            f"WHERE uid={uid} AND is_del=0",
            aiomysql.DictCursor
        ) or []
        fav_ids = [r["style_id"] for r in fav_rows]
        if fav_ids:
            ids = ",".join(map(str, fav_ids))
            offset = (page - 1) * 100
            fav_items = await asql_runner.read_data(
                ("SELECT * FROM justeasy_ai.ai_style "
                 f"WHERE status=1 AND is_del=0 AND is_public=1 AND model={index} "
                 f"AND id IN ({ids}) ORDER BY id DESC LIMIT 100 OFFSET {offset}"),
                aiomysql.DictCursor
            ) or []
            data.extend(fav_items)

        # 我的上传
        exclude = ""
        if data:
            seen = ",".join(str(r["id"]) for r in data)
            exclude = f" AND id NOT IN ({seen})"
        self_items = await asql_runner.read_data(
            ("SELECT * FROM justeasy_ai.ai_style "
             f"WHERE status=1 AND is_del=0 AND model={index} AND uid={uid}"
             f"{exclude} ORDER BY id DESC"),
            aiomysql.DictCursor
        ) or []
        data.extend(self_items)

    # 分支 B：官方 + 个人，并支持 styleid 置顶
    else:
        # 官方
        off = await asql_runner.read_data(
            ("SELECT * FROM justeasy_ai.ai_style "
             f"WHERE classify={classify} AND model={index} AND is_del=0 "
             "AND id>11 AND status=1 AND is_public=1 AND type=1 "
             "ORDER BY sort ASC, id DESC LIMIT 20"),
            aiomysql.DictCursor
        ) or []
        data.extend(off)

        # 个人
        per = await asql_runner.read_data(
            ("SELECT * FROM justeasy_ai.ai_style "
             f"WHERE classify={classify} AND model={index} AND is_del=0 "
             "AND status=1 AND is_public=1 AND type=2 "
             f"AND uid={uid} ORDER BY sort ASC, id DESC LIMIT 20"),
            aiomysql.DictCursor
        ) or []
        data.extend(per)

        # styleid 置顶
        if styleid:
            for i, r in enumerate(data):
                if r["id"] == styleid:
                    data.insert(0, data.pop(i))
                    break
            else:
                one = await asql_runner.read_data(
                    ("SELECT * FROM justeasy_ai.ai_style "
                     f"WHERE id={styleid} AND is_del=0 AND status=1 "
                     f"AND classify={classify} AND model={index} "
                     f"AND (is_public=1 OR uid={uid}) LIMIT 1"),
                    aiomysql.DictCursor
                ) or []
                if one:
                    data.insert(0, one[0])

    # 拼接 pics 完整 URL
    for r in data:
        r["pics"] = base_url + r.get("pics", "")

    return GetStylesResponse(
        status=200,
        msg="",
        success=True,
        list=[GetStylesItemFull(**r) for r in data]
    )


"""
@router.post(
    "/collect",
    response_model=BaseResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def toggle_collect_style(
        request: Request,
        style_id: int = Form(..., description="风格ID"),
        collect_id: int = Form(0, description="收藏夹ID（可选）"),
        type: int = Form(1, description="1=收藏, 2=取消"),
        uid: int = Form(2209440, description="用户ID，默认2209440"),
):
    
    添加或取消收藏接口
    
    # 支持 JSON 请求体
    content_type = request.headers.get("Content-Type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
        style_id = body.get("style_id", style_id)
        collect_id = body.get("collect_id", collect_id)
        type = body.get("type", type)
        uid = body.get("uid", uid)

    if type not in (1, 2):
        return BaseResponse(status=-200, msg="参数错误")

    try:
        if type == 2:
            rows = await asql_runner.read_data((
                f"SELECT id FROM justeasy_ai.ai_style_collect_extend "
                f"WHERE collect_id={collect_id} AND style_id={style_id} "
                f"AND uid={uid} AND is_del=0"
            ), aiomysql.DictCursor) or []
            if not rows:
                return BaseResponse(status=-200, msg="尚未收藏")
            await asql_runner.run_sql(
                f"UPDATE justeasy_ai.ai_style_collect_extend SET is_del=1 "
                f"WHERE collect_id={collect_id} AND style_id={style_id} AND uid={uid}"
            )
            await asql_runner.run_sql(
                f"UPDATE justeasy_ai.ai_style SET collect_num=GREATEST(collect_num-1,0) "
                f"WHERE id={style_id}"
            )
            return BaseResponse(status=200, msg="取消收藏成功")

        style_rows = await asql_runner.read_data((
            f"SELECT * FROM justeasy_ai.ai_style "
            f"WHERE is_del=0 AND status=1 AND id={style_id}"
        ), aiomysql.DictCursor) or []
        if not style_rows:
            return BaseResponse(status=-200, msg="风格不存在")
        if style_rows[0]["uid"] == uid:
            return BaseResponse(status=-200, msg="本人风格，无需收藏")

        if collect_id:
            crows = await asql_runner.read_data((
                f"SELECT * FROM justeasy_ai.ai_style_collect "
                f"WHERE is_del=0 AND id={collect_id}"
            ), aiomysql.DictCursor) or []
            if not crows or crows[0]["uid"] != uid:
                return BaseResponse(status=-200, msg="收藏夹不存在或非本人")
        else:
            crows = await asql_runner.read_data((
                f"SELECT id FROM justeasy_ai.ai_style_collect "
                f"WHERE is_del=0 AND uid={uid}"
            ), aiomysql.DictCursor) or []
            if not crows:
                await asql_runner.run_sql(
                    f"INSERT INTO justeasy_ai.ai_style_collect(name,uid,addtime) "
                    f"VALUES('默认收藏夹',{uid},UNIX_TIMESTAMP())"
                )
                crows = await asql_runner.read_data((
                    f"SELECT id FROM justeasy_ai.ai_style_collect "
                    f"WHERE is_del=0 AND uid={uid} AND name='默认收藏夹'"
                ), aiomysql.DictCursor) or []
            collect_id = crows[0]["id"]

        ext = await asql_runner.read_data((
            f"SELECT id FROM justeasy_ai.ai_style_collect_extend "
            f"WHERE collect_id={collect_id} AND style_id={style_id} "
            f"AND uid={uid} AND is_del=0"
        ), aiomysql.DictCursor) or []
        if ext:
            return BaseResponse(status=-200, msg="已收藏")

        await asql_runner.run_sql(
            f"INSERT INTO justeasy_ai.ai_style_collect_extend("
            f"collect_id,style_id,uid,addtime) "
            f"VALUES({collect_id},{style_id},{uid},UNIX_TIMESTAMP())"
        )
        await asql_runner.run_sql(
            f"UPDATE justeasy_ai.ai_style SET collect_num=collect_num+1 "
            f"WHERE id={style_id}"
        )
        return BaseResponse(status=200, msg="收藏成功")

    except Exception as e:
        logger.exception(f"收藏操作异常: {e}")
        return BaseResponse(status=-200, msg="操作失败")

"""
