"""全局配置"""
from pydantic_settings import BaseSettings
from pydantic import model_validator
from typing import Optional


class Settings(BaseSettings):
    APP_NAME: str = "Career Data Agent Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # 数据库（统一使用 SQLite；如需自定义路径用 DATABASE_URL 覆盖）
    DATABASE_URL: str = "sqlite+aiosqlite:///./career_platform.db"

    @property
    def db_url(self) -> str:
        return self.DATABASE_URL

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: Optional[str] = None

    @property
    def redis_url(self) -> str:
        if self.REDIS_PASSWORD:
            return f"redis://:{self.REDIS_PASSWORD}@{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # JWT
    SECRET_KEY: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALGORITHM: str = "HS256"

    # CORS
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:5174", "http://127.0.0.1:5173"]

    # AI API Keys
    DEEPSEEK_API_KEY: Optional[str] = None
    DEEPSEEK_API_BASE: str = "https://api.deepseek.com/v1"
    KIMI_API_KEY: Optional[str] = None

    # CareerLoop 跨端桥接（仅服务端访问，密钥不得下发到浏览器）
    CAREERLOOP_BRIDGE_BASE_URL: str = "http://127.0.0.1:8080/internal/career-platform/v1"
    CAREERLOOP_BRIDGE_KEY: Optional[str] = None
    CAREERLOOP_BRIDGE_TIMEOUT_SECONDS: float = 5.0
    CAREERLOOP_LINK_WINDOW_SECONDS: int = 600
    CAREERLOOP_LINK_MAX_ATTEMPTS: int = 8
    CAREERLOOP_LINK_FAILURE_THRESHOLD: int = 5
    CAREERLOOP_LINK_COOLDOWN_SECONDS: int = 900

    # 登录失败防爆破（进程内；当前部署为单 Uvicorn worker）
    AUTH_LOGIN_WINDOW_SECONDS: int = 900
    AUTH_LOGIN_MAX_FAILURES_PER_ACCOUNT: int = 8
    AUTH_LOGIN_MAX_FAILURES_PER_IP: int = 30

    # Ollama 本地大模型（OpenAI 兼容接口，默认 http://localhost:11434/v1）
    OLLAMA_BASE_URL: str = "http://localhost:11434/v1"
    OLLAMA_MODEL: str = "qwen2.5:7b"
    OLLAMA_EMBEDDING_MODEL: Optional[str] = "nomic-embed-text"

    # 邮箱 / SMTP（用于注册邮箱验证码）
    SMTP_HOST: str = "smtp.qq.com"
    SMTP_PORT: int = 465  # 465=SSL, 587=STARTTLS
    SMTP_USER: Optional[str] = None      # 发件邮箱，如 3218778592@qq.com
    SMTP_PASSWORD: Optional[str] = None  # QQ 邮箱授权码（非登录密码）
    SMTP_FROM_NAME: str = "智绘职路 CareerLoop"
    EMAIL_CODE_TTL: int = 300            # 验证码有效期（秒）
    EMAIL_CODE_COOLDOWN: int = 60        # 同一邮箱重复发送的最短间隔（秒）
    EMAIL_CODE_MAX_VERIFY_ATTEMPTS: int = 5
    EMAIL_RATE_WINDOW_SECONDS: int = 600
    EMAIL_SEND_MAX_PER_EMAIL: int = 5
    EMAIL_SEND_MAX_PER_IP: int = 20
    EMAIL_VERIFY_MAX_PER_EMAIL: int = 20
    EMAIL_VERIFY_MAX_PER_IP: int = 60

    # 种子账号只在显式执行 seed.py 时创建；密码没有内置默认值。
    SEED_ADMIN_USERNAME: str = "admin"
    SEED_ADMIN_EMAIL: str = "admin@careerplan.local"
    SEED_ADMIN_PASSWORD: Optional[str] = None
    SEED_DEMO_PASSWORD: Optional[str] = None

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.SMTP_USER and self.SMTP_PASSWORD)

    # Scraper
    DEFAULT_USER_AGENT: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    SCRAPER_TIMEOUT: int = 30
    # TLS verification is always on by default. Disabling it requires both
    # DEBUG=true and this intentionally test-only flag.
    SCRAPER_ALLOW_INSECURE_TEST_TLS: bool = False
    # 演示用 mock 岗位数据源：默认关闭，避免假数据混入真实库；仅本地演示清洗管道时置 true
    ALLOW_MOCK_SOURCES: bool = False

    @property
    def scraper_tls_verify(self) -> bool:
        return not (self.DEBUG and self.SCRAPER_ALLOW_INSECURE_TEST_TLS)

    # WebSocket
    WS_HEARTBEAT_INTERVAL: int = 30
    GROUP_MIN_USERS: int = 3

    @model_validator(mode="after")
    def validate_signing_key(self):
        secret = self.SECRET_KEY.strip()
        weak_markers = (
            "change-before-production",
            "change-in-production",
            "career-platform-secret",
            "your-secret",
        )
        if len(secret) < 32 or any(marker in secret.lower() for marker in weak_markers):
            mode = "开发" if self.DEBUG else "生产"
            raise ValueError(f"{mode}环境 SECRET_KEY 必须是至少 32 位的独立随机值")
        self.SECRET_KEY = secret
        if self.SCRAPER_ALLOW_INSECURE_TEST_TLS and not self.DEBUG:
            raise ValueError(
                "SCRAPER_ALLOW_INSECURE_TEST_TLS 只能在 DEBUG=true 的隔离测试环境启用"
            )
        return self

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"  # 忽略历史遗留的 DB_HOST 等未知环境变量，避免报错


settings = Settings()
