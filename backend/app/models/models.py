"""SQLAlchemy ORM 模型"""
import enum
from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Text, Boolean, Float, DateTime, Date,
    Enum, JSON, ForeignKey, UniqueConstraint, Index
)
from sqlalchemy.orm import relationship
from ..db.database import Base


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    USER = "user"


class UserStatus(str, enum.Enum):
    ACTIVE = "active"
    DISABLED = "disabled"
    BANNED = "banned"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(100), unique=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    nickname = Column(String(50), default="")
    avatar = Column(String(500), default="")
    role = Column(Enum(UserRole), default=UserRole.USER, nullable=False)
    status = Column(Enum(UserStatus), default=UserStatus.ACTIVE, nullable=False)
    is_verified = Column(Boolean, default=False)
    # Every security-sensitive account change increments this value.  Access
    # and refresh tokens carry the revision they were issued against, so old
    # sessions cannot be renewed after logout/password/status/role changes.
    auth_revision = Column(Integer, default=0, server_default="0", nullable=False)

    # 用户画像-职业偏好
    major = Column(String(100), default="")
    target_position = Column(String(100), default="")
    target_city = Column(String(50), default="")
    current_stage = Column(String(50), default="")
    skills = Column(JSON, default=list)  # 技能关键词，如 ["Vue", "TypeScript"]

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    last_login_at = Column(DateTime, nullable=True)

    login_logs = relationship("LoginLog", back_populates="user", lazy="selectin")


class ExternalAccountLink(Base):
    """网站账号与外部产品账号的服务端映射。

    浏览器只提交一次性连接码；external_user_id 只能由受信任的服务端桥接响应写入。
    """
    __tablename__ = "external_account_links"
    __table_args__ = (
        UniqueConstraint("website_user_id", "provider", name="uq_external_link_website_provider"),
        UniqueConstraint("provider", "external_user_id", name="uq_external_link_provider_user"),
        Index("idx_external_link_provider_user", "provider", "external_user_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    website_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider = Column(String(40), nullable=False, default="careerloop")
    external_user_id = Column(String(120), nullable=False)
    external_display_name = Column(String(100), default="")
    linked_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    verified_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    last_sync_at = Column(DateTime, nullable=True)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class CareerLoopLinkLimitState(Base):
    """Persistent rate-limit state for CareerLoop one-time-code attempts.

    Only opaque limiter tokens and timestamps are stored. The submitted
    one-time code never reaches this table.
    """
    __tablename__ = "careerloop_link_limit_states"

    key_type = Column(String(16), primary_key=True)
    key_value = Column(String(120), primary_key=True)
    attempts = Column(JSON, default=list, nullable=False)
    consecutive_failures = Column(Integer, default=0, nullable=False)
    last_failure_at = Column(Float, default=0.0, nullable=False)
    cooldown_until = Column(Float, default=0.0, nullable=False)
    last_seen = Column(Float, default=0.0, nullable=False, index=True)


class LoginLog(Base):
    __tablename__ = "login_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    ip_address = Column(String(45), default="")
    user_agent = Column(String(255), default="")
    login_time = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="login_logs", lazy="joined")


# ---------- 数据采集 ----------

class DataSource(Base):
    """数据源配置"""
    __tablename__ = "data_sources"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    url = Column(String(500), nullable=False)
    scraper_type = Column(String(50), default="static")  # static / api / rss
    frequency = Column(String(20), default="daily")  # hourly / daily / weekly
    selector_config = Column(JSON, default=dict)
    headers = Column(JSON, default=dict)
    status = Column(String(20), default="active")
    last_run_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    tasks = relationship("CollectionTask", back_populates="source", lazy="selectin")


class CollectionTask(Base):
    """采集任务记录"""
    __tablename__ = "collection_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(Integer, ForeignKey("data_sources.id"), nullable=False)
    status = Column(String(20), default="pending")  # pending / running / success / failed
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    records_found = Column(Integer, default=0)
    records_inserted = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    source = relationship("DataSource", back_populates="tasks", lazy="joined")


# ---------- 数仓分层 ----------

class OddsCollectedRecord(Base):
    """ODS层 - 原始采集记录"""
    __tablename__ = "ods_collected_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(Integer, ForeignKey("data_sources.id"), nullable=False)
    task_id = Column(Integer, ForeignKey("collection_tasks.id"), nullable=True)
    raw_content = Column(Text, nullable=False)
    url = Column(String(500), default="")
    etag = Column(String(100), nullable=True)
    collected_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    processed = Column(Boolean, default=False)


class CleaningTask(Base):
    """Data cleaning work item for records that need a new or manual strategy."""
    __tablename__ = "cleaning_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(Integer, ForeignKey("data_sources.id"), nullable=True)
    task_id = Column(Integer, ForeignKey("collection_tasks.id"), nullable=True)
    data_type = Column(String(40), default="unknown")
    title = Column(String(200), nullable=False)
    reason = Column(Text, default="")
    status = Column(String(30), default="pending")  # pending / planning / resolved / ignored
    priority = Column(String(20), default="normal")
    sample_count = Column(Integer, default=0)
    samples = Column(JSON, default=list)
    recommended_workflow = Column(String(100), default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class DwdJobPost(Base):
    """DWD层 - 岗位明细"""
    __tablename__ = "dwd_job_posts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    company = Column(String(200), default="")
    salary_min = Column(Float, nullable=True)
    salary_max = Column(Float, nullable=True)
    city = Column(String(50), default="")
    district = Column(String(50), default="")
    education = Column(String(30), default="")
    experience = Column(String(30), default="")
    category = Column(String(50), default="")
    description = Column(Text, default="")
    source = Column(String(100), default="")
    source_url = Column(String(500), default="")
    publish_date = Column(Date, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("idx_job_city", "city"),
        Index("idx_job_category", "category"),
        Index("idx_job_publish", "publish_date"),
    )


class DwdCareerArticles(Base):
    """DWD层 - 政策/资讯"""
    __tablename__ = "dwd_career_articles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(300), nullable=False)
    summary = Column(Text, default="")
    content = Column(Text, default="")
    source = Column(String(100), default="")
    source_url = Column(String(500), default="")
    publish_date = Column(Date, nullable=True)
    tags = Column(JSON, default=list)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class DwsSourceDailyStats(Base):
    """DWS层 - 按天/渠道统计"""
    __tablename__ = "dws_source_daily_stats"
    __table_args__ = (
        UniqueConstraint("stat_date", "source_id", name="uq_stat_date_source"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    stat_date = Column(Date, nullable=False)
    source_id = Column(Integer, ForeignKey("data_sources.id"), nullable=True)
    source_name = Column(String(100), default="")
    success_count = Column(Integer, default=0)
    fail_count = Column(Integer, default=0)
    new_records = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class DwsLocationStats(Base):
    """DWS层 - 地域分布"""
    __tablename__ = "dws_location_stats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    stat_date = Column(Date, nullable=False)
    city = Column(String(50), nullable=False)
    job_count = Column(Integer, default=0)
    longitude = Column(Float, nullable=True)
    latitude = Column(Float, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


# ---------- 数字员工 ----------

class Agent(Base):
    """数字员工/Agent 配置"""
    __tablename__ = "agents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    role_type = Column(String(50), nullable=False)  # policy_analyst / data_analyst / safety_auditor
    system_prompt = Column(Text, default="")
    skills = Column(JSON, default=list)  # ["query_career_data", "analyze_message_safety", ...]
    model = Column(String(50), default="deepseek-chat")
    temperature = Column(Float, default=0.7)
    status = Column(String(20), default="active")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class AgentConversation(Base):
    """数字员工会话（一个用户与一个数字员工的一段持久化对话）。"""
    __tablename__ = "agent_conversations"
    __table_args__ = (
        Index("idx_agent_conv_user_agent", "user_id", "agent_id", "last_message_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    agent_id = Column(Integer, ForeignKey("agents.id"), nullable=False)
    title = Column(String(200), default="新会话")
    last_message_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class AgentMessage(Base):
    """数字员工会话内的一条消息（用户或数字员工），持久化后重启不丢、可回看。"""
    __tablename__ = "agent_messages"
    __table_args__ = (
        Index("idx_agent_msg_conv", "conversation_id", "id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("agent_conversations.id"), nullable=False)
    role = Column(String(20), default="user")   # user / assistant
    content = Column(Text, default="")
    tools = Column(JSON, default=list)          # assistant 消息的技能调用痕迹
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


# ---------- 工作流 ----------

class WorkflowDefinition(Base):
    """工作流定义：用于登记 Coze / 自研 / 系统内置工作流。"""
    __tablename__ = "workflow_definitions"
    __table_args__ = (
        UniqueConstraint("code", name="uq_workflow_code"),
        Index("idx_workflow_type_status", "workflow_type", "status"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(80), nullable=False)
    name = Column(String(120), nullable=False)
    workflow_type = Column(String(40), default="integration")  # integration / persona / rag / system
    source = Column(String(40), default="builtin")             # coze / builtin / imported
    version = Column(String(30), default="1.0.0")
    description = Column(Text, default="")
    trigger_modes = Column(JSON, default=list)                 # chat_mention / agent_panel / admin_manual / batch
    definition = Column(JSON, default=dict)                    # nodes / edges / schemas / prompt metadata
    mermaid = Column(Text, default="")
    status = Column(String(20), default="active")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class WorkflowRun(Base):
    """工作流运行记录。"""
    __tablename__ = "workflow_runs"
    __table_args__ = (
        Index("idx_workflow_runs_workflow_time", "workflow_id", "created_at"),
        Index("idx_workflow_runs_user_time", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    workflow_id = Column(Integer, ForeignKey("workflow_definitions.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    trigger_mode = Column(String(40), default="agent_panel")
    room_id = Column(Integer, nullable=True)
    status = Column(String(20), default="success")
    input_payload = Column(JSON, default=dict)
    output_payload = Column(JSON, default=dict)
    admin_summary = Column(JSON, default=dict)
    error_message = Column(Text, default="")
    started_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


# ---------- 数据清洗规则 ----------

class CleaningRule(Base):
    """数据清洗规则 - 可配置的规则引擎"""
    __tablename__ = "cleaning_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)             # 规则名，如"成都城市标准化"
    field = Column(String(50), nullable=False)              # 作用字段: title/company/salary_text/city/education
    rule_type = Column(String(30), default="replace")       # replace / regex / map / remove / classify
    pattern = Column(String(500), default="")               # 匹配模式（正则或文本）
    replacement = Column(String(200), default="")           # 替换值
    mapping = Column(JSON, default=dict)                    # 映射表（map类型用）
    priority = Column(Integer, default=100)                 # 优先级（越小越优先）
    enabled = Column(Boolean, default=True)                 # 是否启用
    description = Column(String(300), default="")           # 规则说明
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


# ---------- 社交聊天 ----------

class ChatRoom(Base):
    """聊天室"""
    __tablename__ = "chat_rooms"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    description = Column(String(500), default="")
    room_type = Column(String(20), default="group")  # group / match_group
    tags = Column(JSON, default=list)
    announcement = Column(String(1000), default="")  # 系统/管理员群公告
    is_active = Column(Boolean, default=True)         # False = 已封禁/已解散
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ChatRoomMember(Base):
    """聊天室成员"""
    __tablename__ = "chat_room_members"
    __table_args__ = (
        UniqueConstraint("room_id", "user_id", name="uq_room_user"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    room_id = Column(Integer, ForeignKey("chat_rooms.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    joined_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    is_muted = Column(Boolean, default=False)


class ChatMessage(Base):
    """聊天消息"""
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("idx_chat_room_time", "room_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    room_id = Column(Integer, ForeignKey("chat_rooms.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    content = Column(Text, nullable=False)
    message_type = Column(String(20), default="text")  # text / image / file
    attachment_url = Column(String(500), default="")
    attachment_name = Column(String(255), default="")   # 原始文件名（file 类型用）
    attachment_size = Column(Integer, default=0)         # 文件字节数（file 类型用）
    reply_to_id = Column(Integer, ForeignKey("chat_messages.id"), nullable=True)
    is_recalled = Column(Boolean, default=False)
    recalled_at = Column(DateTime, nullable=True)
    hidden_at = Column(DateTime, nullable=True)          # 发送时房间已被封禁/发送者被禁言，持久隐藏，解封/解禁不会恢复显示
    hidden_reason = Column(String(30), nullable=True)    # room_banned / member_muted
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class UploadedFile(Base):
    """上传文件登记表（按内容哈希去重存储 + 后台集中管理）。

    同一份内容（sha256 相同）只在磁盘保留一份，重复上传只累加引用计数，
    既满足"文件收发"，又满足后台"优化存储逻辑、避免重复存储"的要求。
    """
    __tablename__ = "uploaded_files"
    __table_args__ = (
        Index("idx_uploaded_sha", "sha256"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    sha256 = Column(String(64), unique=True, nullable=False)
    url = Column(String(500), nullable=False)
    original_name = Column(String(255), default="")
    content_type = Column(String(120), default="")
    size = Column(Integer, default=0)
    category = Column(String(20), default="file")   # file / image
    ref_count = Column(Integer, default=1)           # 被引用次数（重复上传 +1）
    uploader_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_used_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


# ---------- 内容审核 ----------

class ModerationRecord(Base):
    """审核记录"""
    __tablename__ = "moderation_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(Integer, ForeignKey("chat_messages.id"), nullable=False)
    risk_level = Column(String(20), default="normal")  # normal / low / medium / high
    risk_category = Column(String(50), default="")
    analysis = Column(Text, default="")
    reviewed = Column(Boolean, default=False)
    action_taken = Column(String(50), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


# ---------- 智能问数 ----------

class SystemSetting(Base):
    """系统设置（持久化键值，重启不丢）"""
    __tablename__ = "system_settings"

    key = Column(String(64), primary_key=True)
    value = Column(JSON, default=dict)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class VectorRecord(Base):
    """轻量向量索引（零配置：jieba+hashing 向量，存 JSON 列表）"""
    __tablename__ = "vector_records"
    __table_args__ = (
        UniqueConstraint("ref_type", "ref_id", name="uq_vec_ref"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    ref_type = Column(String(30), nullable=False)   # user / job / article / room
    ref_id = Column(Integer, nullable=False)
    text = Column(Text, default="")                  # 原始文本（便于回溯/重建）
    vector = Column(JSON, default=list)              # 归一化后的浮点向量
    dim = Column(Integer, default=0)
    # 向量来源：hash(内置哈希词袋，零配置) / ollama:<model>(如 ollama:bge-m3，真实语义向量)
    backend = Column(String(50), default="hash")
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class CrawlRequest(Base):
    """用户按需爬取申请（资料查询员处理）"""
    __tablename__ = "crawl_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    url = Column(String(500), nullable=False)
    reason = Column(String(300), default="")
    # pending(待人工审核) / approved / rejected / running / done / failed
    status = Column(String(20), default="pending")
    risk_level = Column(String(20), default="normal")   # normal / low / medium / high / blocked
    risk_note = Column(String(300), default="")
    source_id = Column(Integer, ForeignKey("data_sources.id"), nullable=True)
    result_summary = Column(String(500), default="")
    origin = Column(String(20), default="api")          # api / chat / query
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    reviewed_at = Column(DateTime, nullable=True)


class Resume(Base):
    """用户简历（结构化，支持多份 + 简历顾问 AI 评分）"""
    __tablename__ = "resumes"
    __table_args__ = (
        Index("idx_resume_user", "user_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String(100), default="我的简历")

    # 简历头部
    real_name = Column(String(50), default="")
    phone = Column(String(30), default="")
    email = Column(String(100), default="")
    intended_position = Column(String(100), default="")
    intended_city = Column(String(50), default="")

    # 正文分段（自由文本，便于编辑与 AI 解析）—— 兼容旧数据，派生自 content
    education = Column(Text, default="")
    experience = Column(Text, default="")
    projects = Column(Text, default="")
    skill_text = Column(Text, default="")
    self_evaluation = Column(Text, default="")

    # 灵活结构化内容（JSON 字符串）：basics + 自定义板块/字段，编辑器/预览/PDF 的数据源
    content = Column(Text, default="")

    # 简历顾问 AI 结果（最近一次）
    ai_score = Column(Integer, nullable=True)
    ai_feedback = Column(Text, default="")
    ai_target_job = Column(String(200), default="")
    last_optimized_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class Friendship(Base):
    """好友关系 / 好友申请"""
    __tablename__ = "friendships"
    __table_args__ = (
        UniqueConstraint("from_user_id", "to_user_id", name="uq_friend_pair"),
        Index("idx_friend_to_status", "to_user_id", "status"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    from_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    to_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(20), default="pending")   # pending / accepted / rejected
    # 好友备注名：各自视角独立。from_remark 为发起方给对方起的备注，to_remark 为接收方给对方起的备注。
    from_remark = Column(String(50), default="")
    to_remark = Column(String(50), default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class JobApplication(Base):
    """岗位投递追踪"""
    __tablename__ = "job_applications"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_user_job_apply"),
        Index("idx_apply_user_status", "user_id", "status"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    job_id = Column(Integer, ForeignKey("dwd_job_posts.id"), nullable=False)
    resume_id = Column(Integer, ForeignKey("resumes.id"), nullable=True)
    status = Column(String(20), default="saved")   # saved/applied/written_test/interview/offer/rejected
    notes = Column(Text, default="")
    timeline = Column(JSON, default=list)            # [{status, note, at}]
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class Favorite(Base):
    """用户收藏（岗位 / 资讯）"""
    __tablename__ = "favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_id", name="uq_user_favorite"),
        Index("idx_fav_user_type", "user_id", "target_type"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_type = Column(String(20), nullable=False)   # job / article
    target_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class LlmUsageLog(Base):
    """LLM API 调用用量日志（Token 统计）"""
    __tablename__ = "llm_usage_logs"
    __table_args__ = (
        Index("idx_llm_usage_created", "created_at"),
        Index("idx_llm_usage_source", "source"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    provider = Column(String(30), default="deepseek")
    model = Column(String(80), default="")
    source = Column(String(40), default="api")   # chat / resume / interview / rag / query / crawl / agent / ...
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    cost_yuan = Column(Float, default=0.0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Notification(Base):
    """站内消息通知"""
    __tablename__ = "notifications"
    __table_args__ = (
        Index("idx_notif_user_read", "user_id", "is_read"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    type = Column(String(30), default="system")   # system / crawl / moderation / interview
    title = Column(String(200), default="")
    content = Column(Text, default="")
    link = Column(String(200), default="")        # 前端跳转路径（hash 路由），如 /query
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class InterviewSession(Base):
    """AI 模拟面试会话（多面试官协作）"""
    __tablename__ = "interview_sessions"
    __table_args__ = (
        Index("idx_iv_user", "user_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_position = Column(String(120), default="")
    job_id = Column(Integer, nullable=True)
    status = Column(String(20), default="ongoing")        # ongoing / finished
    panel = Column(JSON, default=list)                     # [{role, interviewer, focus, content}]
    transcript = Column(JSON, default=list)                # [{role, interviewer, focus, content}]
    turn_index = Column(Integer, default=0)                # 已完成的问答轮次
    total_turns = Column(Integer, default=6)
    report = Column(JSON, nullable=True)                   # 终评报告
    overall_score = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class CareerAssessment(Base):
    """职业测评记录（问卷 + 维度分 + 职业规划师解读）"""
    __tablename__ = "career_assessments"
    __table_args__ = (
        Index("idx_assess_user", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    answers = Column(JSON, default=dict)                   # {q1: "a", ...}
    dimensions = Column(JSON, default=list)                # [{key, name, score, full}]
    directions = Column(JSON, default=list)                # top3 推荐方向
    ai_report = Column(Text, default="")                   # 职业规划师解读
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class UserFeedback(Base):
    """用户意见反馈"""
    __tablename__ = "user_feedbacks"
    __table_args__ = (Index("idx_feedback_user", "user_id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    category = Column(String(30), default="general")   # general / bug / feature
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))



class DataQueryLog(Base):
    """智能问数日志"""
    __tablename__ = "data_query_logs"
    __table_args__ = (
        Index("idx_query_user_time", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    question = Column(Text, nullable=False)
    generated_sql = Column(Text, default="")
    result_preview = Column(JSON, default=dict)
    explanation = Column(Text, default="")
    chart_type = Column(String(30), default="table")
    status = Column(String(20), default="success")
    error_message = Column(String(500), default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    reviewed_at = Column(DateTime, nullable=True)


class UserEvent(Base):
    """统一用户行为事件池，用于画像闭环和后续 RAG 知识库入库候选。"""
    __tablename__ = "user_events"
    __table_args__ = (
        Index("idx_user_events_user_processed", "user_id", "processed", "created_at"),
        Index("idx_user_events_type_time", "event_type", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    event_type = Column(String(50), nullable=False)
    content = Column(Text, default="")
    source = Column(String(50), default="api")
    source_id = Column(String(100), default="")
    metadata_json = Column("metadata", JSON, default=dict)
    processed = Column(Boolean, default=False)
    processed_at = Column(DateTime, nullable=True)
    process_error = Column(String(500), default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class KnowledgeChunk(Base):
    """RAG 知识库切块，覆盖岗位、资讯、采集原文和高价值用户事件。"""
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("source_type", "source_id", "chunk_index", name="uq_knowledge_chunk_source"),
        Index("idx_knowledge_source", "source_type", "source_id"),
        Index("idx_knowledge_updated", "updated_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_type = Column(String(30), nullable=False)  # job / article / ods / user_event
    source_id = Column(Integer, nullable=False)
    chunk_index = Column(Integer, default=0)
    title = Column(String(300), default="")
    content = Column(Text, default="")
    source_url = Column(String(500), default="")
    metadata_json = Column("metadata", JSON, default=dict)
    content_hash = Column(String(64), default="", index=True)
    indexed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class KnowledgeVector(Base):
    """RAG 知识库向量，和 chunk 一一对应。"""
    __tablename__ = "knowledge_vectors"
    __table_args__ = (
        UniqueConstraint("chunk_id", name="uq_knowledge_vector_chunk"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    chunk_id = Column(Integer, ForeignKey("knowledge_chunks.id"), nullable=False, index=True)
    vector = Column(JSON, default=list)
    dim = Column(Integer, default=0)
    embedding_model = Column(String(80), default="local-hashing-v1")
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
