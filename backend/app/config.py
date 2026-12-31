from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
DEFAULT_SQLITE_URL = f"sqlite:///{(DATA_DIR / 'pms.db').as_posix()}"


class Settings(BaseSettings):
    """应用配置。所有字段都可以通过环境变量或 backend/.env 覆盖。"""

    app_name: str = "飞舟 PMS"
    app_env: str = "development"
    app_tz: str = "Asia/Shanghai"
    database_url: str = DEFAULT_SQLITE_URL
    cors_origins: str = "*"

    # 运行日志（控制台始终输出；LOG_FILE 设置后同时写入文件，相对路径基于 backend/）
    log_level: str = "INFO"
    log_file: str = ""

    # OpenAI 兼容模型（默认 DeepSeek）。留空则 AI 助手自动使用内置本地模式。
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_reasoning_effort: str = ""
    llm_timeout_seconds: float = 90.0
    llm_max_steps: int = 50

    # 阿里云 OSS（图片上传）
    oss_access_key_id: str = ""
    oss_access_key_secret: str = ""
    oss_bucket: str = ""
    oss_endpoint: str = "oss-cn-hangzhou.aliyuncs.com"
    # 可选：自定义访问域名（如 CDN / 绑定域名）；留空时按 https://{bucket}.{endpoint} 生成完整链接
    oss_public_base_url: str = ""
    oss_upload_prefix: str = "pms/images"
    oss_attachment_prefix: str = "pms/attachments"

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def resolved_database_url(self) -> str:
        return self.database_url or DEFAULT_SQLITE_URL

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
