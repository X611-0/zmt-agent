"""
文案/案例知识库 API
- POST   /api/knowledge/cases          新增文案
- POST   /api/knowledge/cases/batch    批量导入
- GET    /api/knowledge/cases          列表/关键词过滤
- GET    /api/knowledge/cases/{id}     详情
- DELETE /api/knowledge/cases/{id}     删除

- GET    /api/knowledge/search         向量相似检索（RAG）
- POST   /api/knowledge/index/rebuild  重建全量 FAISS 索引
- GET    /api/knowledge/index/stats    索引状态
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.db.models import ContentCase
from app.services import content_case_service as svc
from app.services import rag_service

router = APIRouter(prefix="/knowledge", tags=["文案知识库"])


# ---------- Pydantic Schemas ----------


class CaseCreate(BaseModel):
    title: str = Field(..., description="标题")
    content: str = Field(..., description="正文/摘要")
    platform: str | None = Field(None, description="来源平台：weibo/zhihu/douyin/bilibili/other")
    topic: str | None = Field(None, description="关联热点话题")
    tags: str | None = Field(None, description="逗号分隔标签，如：情感,职场")
    source_url: str | None = Field(None, description="原始链接")
    likes: int | None = Field(None, description="点赞数")
    views: int | None = Field(None, description="播放/阅读量")


class CaseOut(BaseModel):
    id: int
    title: str
    content: str
    platform: str | None
    topic: str | None
    tags: str | None
    source_url: str | None
    likes: int | None
    views: int | None
    created_at: str

    @classmethod
    def from_orm_obj(cls, obj: ContentCase) -> "CaseOut":
        return cls(
            id=obj.id,
            title=obj.title,
            content=obj.content,
            platform=obj.platform,
            topic=obj.topic,
            tags=obj.tags,
            source_url=obj.source_url,
            likes=obj.likes,
            views=obj.views,
            created_at=obj.created_at.isoformat() if obj.created_at else "",
        )


class SearchResult(BaseModel):
    id: int
    title: str
    platform: str | None
    topic: str | None
    tags: str | None
    source_url: str | None
    score: float


# ---------- CRUD 接口 ----------


@router.post("/cases", response_model=CaseOut, summary="新增文案案例")
async def create_case(body: CaseCreate, session: AsyncSession = Depends(get_session)):
    case = await svc.create_case(
        session,
        title=body.title,
        content=body.content,
        platform=body.platform,
        topic=body.topic,
        tags=body.tags,
        source_url=body.source_url,
        likes=body.likes,
        views=body.views,
    )
    # 增量写入索引
    try:
        rag_service.add_to_index(
            case_id=case.id,
            embed_text=case.embed_text or "",
            meta={
                "title": case.title,
                "platform": case.platform,
                "topic": case.topic,
                "tags": case.tags,
                "source_url": case.source_url,
                "likes": case.likes,
                "views": case.views,
            },
        )
    except Exception:
        pass  # 索引失败不影响写库
    return CaseOut.from_orm_obj(case)


@router.post("/cases/batch", summary="批量导入文案案例")
async def batch_create(
    items: list[CaseCreate], session: AsyncSession = Depends(get_session)
):
    raw = [item.model_dump() for item in items]
    cases = await svc.batch_create_cases(session, raw)
    # 增量写入索引
    try:
        for c in cases:
            rag_service.add_to_index(
                case_id=c.id,
                embed_text=c.embed_text or "",
                meta={
                    "title": c.title,
                    "platform": c.platform,
                    "topic": c.topic,
                    "tags": c.tags,
                    "source_url": c.source_url,
                    "likes": c.likes,
                    "views": c.views,
                },
            )
    except Exception:
        pass
    return {"created": len(cases), "ids": [c.id for c in cases]}


@router.get("/cases", summary="列出文案案例（支持过滤）")
async def list_cases(
    platform: str | None = Query(None, description="按平台过滤"),
    topic: str | None = Query(None, description="按话题过滤"),
    tags: str | None = Query(None, description="按标签过滤"),
    keyword: str | None = Query(None, description="标题/内容关键词"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    cases = await svc.list_cases(
        session,
        platform=platform,
        topic=topic,
        tags=tags,
        keyword=keyword,
        skip=skip,
        limit=limit,
    )
    return [CaseOut.from_orm_obj(c) for c in cases]


@router.get("/cases/{case_id}", response_model=CaseOut, summary="文案详情")
async def get_case(case_id: int, session: AsyncSession = Depends(get_session)):
    case = await svc.get_case(session, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="案例不存在")
    return CaseOut.from_orm_obj(case)


@router.delete("/cases/{case_id}", summary="删除文案案例")
async def delete_case(case_id: int, session: AsyncSession = Depends(get_session)):
    ok = await svc.delete_case(session, case_id)
    if not ok:
        raise HTTPException(status_code=404, detail="案例不存在")
    return {"deleted": case_id}


# ---------- RAG 检索接口 ----------


@router.get("/search", summary="向量语义检索（RAG）")
async def rag_search(
    query: str = Query(..., description="查询语句，如：科技热点文案写法"),
    top_k: int = Query(5, ge=1, le=20, description="返回结果数"),
):
    try:
        hits = rag_service.search(query, top_k=top_k)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"检索失败: {e}")
    return {"query": query, "results": hits}


# ---------- 索引管理接口 ----------


@router.post("/index/rebuild", summary="重建全量 FAISS 索引")
async def rebuild_index():
    try:
        count = await rag_service.build_index_from_db()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"索引重建失败: {e}")
    return {"indexed": count, "message": "FAISS 索引重建完成"}


@router.get("/index/stats", summary="当前 FAISS 索引状态")
async def index_stats():
    return rag_service.index_stats()
