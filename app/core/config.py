"""应用配置"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """全局配置"""
    # API
    OPENAI_API_KEY: str = ""
    OPENAI_API_BASE: str = ""
    OPENAI_MODEL_TEXT: str = "qwen-plus"
    OPENAI_MODEL_VISION: str = "qwen-vl-plus"
    
    # 图片生成 API（默认复用通义千问的配置）
    IMAGE_API_KEY: str = ""
    IMAGE_API_BASE: str = ""
    IMAGE_MODEL: str = "wanx2.1-t2i-plus"

    # 热搜数据源（可切换）
    HOTLIST_API_BASE: str = "https://api.logoi.cn/api"
    HOTLIST_WEIBO_URL: str = "https://api.logoi.cn/api/hotlist?type=weibo"
    HOTLIST_ZHIHU_URL: str = "https://api.logoi.cn/api/hotlist?type=zhihu"
    HOTLIST_BAIDU_URL: str = "https://api.logoi.cn/api/hotlist?type=baidu"
    HOTLIST_DOUYIN_URL: str = "https://api.logoi.cn/api/hotlist?type=douyin"
    HOTLIST_BILIBILI_URL: str = "https://api.logoi.cn/api/hotlist?type=bilibili"
    
    def get_image_api_key(self) -> str:
        """获取图片 API Key，优先使用 IMAGE_API_KEY，否则复用 OPENAI_API_KEY"""
        return self.IMAGE_API_KEY or self.OPENAI_API_KEY
    
    def get_image_api_base(self) -> str:
        """获取图片 API Base，优先使用 IMAGE_API_BASE，否则复用 OPENAI_API_BASE"""
        return self.IMAGE_API_BASE or self.OPENAI_API_BASE or "https://dashscope.aliyuncs.com/compatible-mode/v1"

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()
