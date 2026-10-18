"""MarkFlow 核心配置（pydantic-settings）。

环境变量与 ``Settings`` 字段一一对应（大小写不敏感），样例见 ``.env.example``。
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置：数据库 / JWT / CORS / 上传 / 存储 / GPU / 权重镜像 / SSE。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 应用 ----
    app_name: str = Field(default="MarkFlow", description="应用名")
    environment: str = Field(default="development", description="运行环境")
    debug: bool = Field(default=True, description="调试模式（控制日志级别）")

    # ---- 数据库 ----
    database_url: str = Field(
        default="postgresql+psycopg://markflow:markflow@localhost:5433/markflow",
        description="PostgreSQL 连接串（SQLAlchemy + psycopg3；宿主机 5432 被占用时映射 5433）",
    )

    # ---- JWT / 认证 ----
    jwt_secret_key: str = Field(
        default="change-me-in-production-please-use-32b-plus",
        description="JWT 签名密钥（生产必须覆盖；占位值已满足 HS256 32 字节最低推荐）",
    )
    jwt_algorithm: str = Field(default="HS256", description="JWT 算法")
    access_token_expire_minutes: int = Field(default=30, description="access 令牌有效期（分钟）")
    refresh_token_expire_days: int = Field(default=7, description="refresh 令牌有效期（天）")

    # ---- CORS ----
    cors_origins: list[str] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"],
        description="允许的前端来源（JSON 数组）",
    )

    # ---- 上传 ----
    upload_chunk_size: int = Field(default=8 * 1024 * 1024, description="分片大小（字节）")
    upload_max_file_size: int = Field(
        default=10 * 1024 * 1024 * 1024, description="单文件大小上限（10GB）"
    )
    upload_session_ttl_hours: int = Field(default=24, description="上传会话保留时长（小时）")
    upload_max_concurrency: int = Field(default=4, description="分片并发上传上限")

    # ---- 存储分层 ----
    storage_root: Path = Field(default=Path("storage"), description="存储根目录")

    # ---- GPU 紧缩模式 ----
    model_pool_mode: str = Field(default="global", description="模型池模式：global/session")
    model_idle_unload_seconds: int = Field(default=300, description="模型闲置卸载阈值（秒）")
    train_device: str = Field(default="cuda:0", description="训练设备（TRAIN_DEVICE=cpu 全局兜底）")
    auto_cpu_fallback: bool = Field(default=True, description="CUDA OOM 首次自动降级 CPU 重试")

    # ---- 推理引擎（M2 智能标注） ----
    inference_engine: str = Field(
        default="stub",
        description="检测引擎：stub（无 GPU 开发占位）/ rex_omni / locate_anything",
    )
    inference_device: str = Field(default="cuda:0", description="推理设备（cuda:0 / cpu）")
    inference_imgsz: int = Field(default=640, description="推理输入尺寸")
    rex_omni_model_path: str = Field(
        default="weights/rex-omni-3b", description="Rex-Omni 权重目录或 HuggingFace 仓库 ID"
    )
    sam21_model_path: str = Field(
        default="weights/sam2.1", description="SAM2.1 权重目录或 HuggingFace 仓库 ID"
    )
    auto_annotate_max_images: int = Field(
        default=200, description="单次自动标注的图片数上限（避免长事务与显存抖动）"
    )

    # ---- 模型权重国内镜像 ----
    weight_source: str = Field(default="auto", description="权重源：auto/modelscope/hf")
    hf_endpoint: str = Field(default="https://hf-mirror.com", description="HF 镜像端点")
    modelscope_cache: Path = Field(
        default=Path("storage/weights/modelscope"), description="ModelScope 缓存目录"
    )
    hf_home: Path = Field(default=Path("storage/weights/hf"), description="HF 缓存目录")

    # ---- SSE ----
    sse_heartbeat_seconds: int = Field(default=15, description="SSE 心跳间隔（秒）")
    sse_recent_events_buffer: int = Field(default=100, description="SSE 最近事件环形缓冲长度")

    @property
    def is_production(self) -> bool:
        """是否生产环境。"""
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """获取进程内单例配置。"""
    return Settings()
