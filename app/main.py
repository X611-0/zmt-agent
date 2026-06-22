"""FastAPI 入口：自媒体辅助智能体"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.api.routes import analysis, content, hotspot, knowledge, publish, quality, video
from app.db.database import init_db
from app.services import rag_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动时：建表 + 加载已有 FAISS 索引
    await init_db()
    rag_service.load_index_on_startup()
    yield
    # 关闭时（如需清理）


app = FastAPI(
    title="自媒体辅助智能体 API",
    description="热点追踪、视频拆解、内容生成、数据分析、半自动发布",
    version="0.1.0",
    lifespan=lifespan,
)

# 挂载静态文件
static_path = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_path), name="static")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(hotspot.router,  prefix="/api")
app.include_router(knowledge.router, prefix="/api")
app.include_router(content.router,   prefix="/api")
app.include_router(video.router,     prefix="/api")
app.include_router(analysis.router,  prefix="/api")
app.include_router(quality.router,   prefix="/api")
app.include_router(publish.router,   prefix="/api")


@app.get("/")
async def root():
    """返回前端页面"""
    index_path = static_path / "index.html"
    return FileResponse(index_path)


@app.get("/health")
async def health():
    return {"status": "ok"}
