from typing import Optional, Dict

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置"""

    # 应用基础配置
    app_name: str = "LoomAI Backend"
    app_version: str = "1.0.0"
    debug: bool = True
    secret_key: str = "your-secret-key-change-this-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 43200  # 30天 = 30 * 24 * 60 = 43200分钟
    refresh_token_expire_days: int = 30

    # 数据库配置
    database_url: str = "sqlite:///./data/loom_ai.db"
    sqlalchemy_echo: bool = False

    # Redis配置
    redis_url: str = "redis://localhost:6379/0"
    # 任务看门狗（处理超时/卡住任务）
    task_watchdog_enabled: bool = True
    task_watchdog_interval_seconds: int = 60
    task_watchdog_processing_timeout_seconds: int = 720
    task_watchdog_queued_timeout_seconds: int = 300
    task_watchdog_max_retries: int = 2
    task_watchdog_lock_seconds: int = 240
    task_watchdog_batch_size: int = 50
    extract_pattern_combined_branch_timeout_seconds: int = 360
    extract_pattern_combined_early_return_success_count: int = 4
    extract_pattern_general_workflow_attempts: int = 2
    # 下游API并发上限配置（按服务商/客户端粒度）
    api_concurrency_limits: Dict[str, int] = Field(
        default_factory=lambda: {
            "apyi_gemini": 50,
            "apyi_openai": 50,
            "tuzi_openai": 20,
            "tuzi_banana": 1,  # Native inline 8K responses are large.
            "seedream": 2,
            "ai302_grok": 20,
            "gpt4o": 50,
            "runninghub": 100,
            "gqch": 6,
            "haoee_maas": 4,
            "krapi_gemini": 4,
            "meitu": 5,
            "vectorizer": 2,
            "zfy_vectorizer": 10,
            "vector_webapi": 10,
            "a8_vectorizer": 10,
            "liblib": 2,
            "dewatermark": 2,
            "jimeng": 2,
        }
    )

    @field_validator("api_concurrency_limits")
    @classmethod
    def include_provider_limits(cls, value: Dict[str, int]) -> Dict[str, int]:
        # Supply defaults for providers added after older environment overrides.
        return {"seedream": 2, "tuzi_banana": 1, **value}

    seedream_base_url: str = "https://a6.zifeiyuai.top:2345"
    seedream_api_key: str = ""
    seedream_api_key_file: str = "./data/.env.seedream"
    seedream_poll_interval_seconds: float = Field(default=3, gt=0)
    seedream_poll_timeout_seconds: float = Field(default=600, gt=0)

    # 第三方API配置
    # Tuzi: native Nano Banana 3 and existing Tuzi routes
    tuzi_api_key: str = ""
    tuzi_banana_api_key: str = Field(default="", repr=False)
    tuzi_base_url: str = "https://api.tu-zi.com"

    @property
    def effective_tuzi_banana_key(self) -> str:
        """Use the shared credential only if the dedicated key is blank."""
        return self.tuzi_banana_api_key.strip() or self.tuzi_api_key.strip()

    # Apyi API配置 (主要配置)
    apiyi_api_key: str = ""
    apiyi_base_url: str = "https://api.apiyi.com"

    # 302.AI API配置
    ai302_api_key: str = ""
    ai302_base_url: str = "https://api.302ai.com"
    ai302_file_base_url: str = "https://file.302ai.cn"
    ai302_grok_poll_interval_seconds: int = 3
    ai302_grok_poll_timeout_seconds: int = 180
    
    # 美图API配置
    meitu_api_key: str = ""
    meitu_api_secret: str = ""
    meitu_base_url: str = "https://openapi.meitu.com"
    
    # Dewatermark.ai API配置
    dewatermark_api_key: str = ""
    
    # Vectorizer API配置
    vectorizer_api_key: str = ""
    vectorizer_api_secret: str = ""
    vectorizer_primary_provider: str = "zfy"
    vectorizer_default_format: str = ".eps"
    vectorizer_fallback_to_legacy: bool = False
    vector_zfy_base_url: str = "https://a8.zifeiyuai.top:2345"
    vector_zfy_api_key: str = ""
    vector_zfy_poll_timeout: int = 3000
    vector_zfy_poll_interval: int = 2
    vector_webapi_key: str = ""
    vector_webapi_base_url: str = "http://mm.kknc.site/webapi/webapi.php"
    vector_webapi_poll_timeout: int = 180
    vector_webapi_poll_interval: int = 2
    
    # 即梦API配置
    jimeng_api_key: str = ""
    jimeng_api_secret: str = ""
    jimeng_base_url: str = "https://visual.volcengineapi.com"
    
    # Liblib AI API配置
    liblib_api_url: str = "https://openapi.liblibai.cloud"
    liblib_template_uuid: str = "4df2efa0f18d46dc9758803e478eb51c"
    liblib_workflow_uuid: str = "18d5858e862d474abe93c72b2fb1b8cc"
    liblib_access_key: str = ""
    liblib_secret_key: str = ""

    # GQCH API配置
    gqch_api_base_url: str = "https://gqch.haoee.com"
    gqch_api_key: str = ""

    # Haoee MaaS API配置
    haoee_maas_api_key: str = ""
    haoee_maas_base_url: str = "https://maas.haoee.com"
    haoee_maas_default_preview_model: str = "gemini-3-pro-image-preview-lite"

    # Kr API / New API配置
    krapi_api_key: str = ""
    krapi_base_url: str = "https://ai.krapi.cn"
    krapi_default_image_model: str = "T香蕉pro"

    # RunningHub API配置
    runninghub_api_base_url: str = "https://www.runninghub.cn"
    runninghub_api_key: str = ""
    runninghub_workflow_id_positioning: str = "1986836989553094657"
    runninghub_positioning_node_id: str = "78"
    runninghub_positioning_field_name: str = "image"
    runninghub_workflow_id_vr2: str = "2011795668771282946"
    runninghub_vr2_node_id: str = "53"
    runninghub_vr2_field_name: str = "image"
    # 4K超清工作流
    runninghub_workflow_id_4k_ultra: str = "2013140407315599361"
    runninghub_4k_ultra_node_id: str = "53"
    runninghub_4k_ultra_field_name: str = "image"
    runninghub_workflow_id_rh_double_1480: str = "1989745217626624002"
    runninghub_rh_double_1480_node_id: str = "184"
    runninghub_rh_double_1480_field_name: str = "image"
    runninghub_workflow_id_rh_double_1800: str = "1989304736878874625"
    runninghub_rh_double_1800_node_id: str = "184"
    runninghub_rh_double_1800_field_name: str = "image"
    runninghub_workflow_id_consistent_dewatermark: str = "2003092571939307521"
    runninghub_consistent_dewatermark_node_id: str = "166"
    runninghub_consistent_dewatermark_field_name: str = "image"
    runninghub_workflow_id_seamless_loop: str = "2051633462460862466"
    runninghub_seamless_loop_image_node_id: str = "209"
    runninghub_seamless_loop_image_field_name: str = "image"
    runninghub_seamless_loop_direction_node_id: str = "458"
    runninghub_seamless_loop_direction_field_name: str = "value"
    runninghub_workflow_id_expand_image: str = "2003492006125051905"
    runninghub_expand_image_node_id: str = "166"
    runninghub_expand_image_field_name: str = "image"
    runninghub_expand_top_node_id: str = "200"
    runninghub_expand_left_node_id: str = "202"
    runninghub_expand_right_node_id: str = "203"
    runninghub_expand_bottom_node_id: str = "201"
    runninghub_expand_margin_field_name: str = "value"
    runninghub_expand_prompt_node_id: str = ""
    runninghub_expand_prompt_field_name: str = "text"
    runninghub_workflow_id_similar_image: str = "1995318457082294274"
    runninghub_consistent_similar_image_node_id: str = "65"
    runninghub_consistent_similar_image_field_name: str = "image"
    # 保留旧的刺绣 AI App 配置，便于后续其他功能复用
    runninghub_ai_app_id_embroidery: str = "1996892864644894722"
    runninghub_ai_app_embroidery_image_node_id: str = "3"
    runninghub_ai_app_embroidery_image_field_name: str = "image"
    runninghub_ai_app_embroidery_size_node_id: str = "8"
    runninghub_ai_app_embroidery_size_field_name: str = "size"
    runninghub_ai_app_embroidery_text_node_id: str = "10"
    runninghub_ai_app_embroidery_text_field_name: str = "text"
    runninghub_workflow_id_embroidery: str = "2035586261913706498"
    runninghub_embroidery_node_id: str = "3"
    runninghub_embroidery_field_name: str = "image"
    # 提取花型通用1 专用工作流（四张图模式）
    runninghub_workflow_id_extract_general1_1: str = "1991764696648855553"
    runninghub_extract_general1_node_id_1: str = "184"
    runninghub_extract_general1_field_name_1: str = "image"
    runninghub_workflow_id_extract_general1_2: str = "1991764913408536578"
    runninghub_extract_general1_node_id_2: str = "184"
    runninghub_extract_general1_field_name_2: str = "image"
    runninghub_workflow_id_extract_general1_3: str = "2006977645929570305"
    runninghub_extract_general1_node_id_3: str = "184"
    runninghub_extract_general1_field_name_3: str = "image"
    runninghub_workflow_id_extract_general1_4: str = "2006977821494747137"
    runninghub_extract_general1_node_id_4: str = "184"
    runninghub_extract_general1_field_name_4: str = "image"
    # 提取花型通用1 两张图模式
    runninghub_workflow_id_extract_general1_2img_1: str = "2011803216492634113"
    runninghub_extract_general1_2img_node_id_1: str = "184"
    runninghub_extract_general1_2img_field_name_1: str = "image"
    runninghub_workflow_id_extract_general1_2img_2: str = "2011803243768193026"
    runninghub_extract_general1_2img_node_id_2: str = "184"
    runninghub_extract_general1_2img_field_name_2: str = "image"
    # 提取花型通用1 一张图模式
    runninghub_workflow_id_extract_general1_1img: str = "2011803052889612290"
    runninghub_extract_general1_1img_node_id: str = "184"
    runninghub_extract_general1_1img_field_name: str = "image"
    # 提取花型综合模式 RunningHub 工作流
    runninghub_workflow_id_extract_combined_3: str = "2006977645929570305"
    runninghub_workflow_id_extract_combined_4: str = "2004397396601831426"
    runninghub_extract_combined_node_id: str = "184"
    runninghub_extract_combined_field_name: str = "image"
    runninghub_poll_interval_seconds: int = 5
    runninghub_poll_timeout_seconds: int = 600

    # 阿里云OSS配置
    oss_access_key_id: str = ""
    oss_access_key_secret: str = ""
    oss_endpoint: str = "https://oss-cn-hangzhou.aliyuncs.com"
    oss_bucket_name: str = ""
    oss_bucket_domain: str = ""
    oss_expiration_time: int = 3600  # URL过期时间（秒）

    # 文件存储配置
    upload_path: str = "./uploads"
    max_file_size: int = 100 * 1024 * 1024  # 100MB hard upload limit
    max_image_width: int = 4000
    max_image_height: int = 4000
    allowed_extensions: str = "png,jpg,jpeg,gif,bmp,webp,svg"

    # AWS S3配置 (可选)
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_bucket_name: Optional[str] = None
    aws_region: str = "us-east-1"

    # 支付配置
    stripe_secret_key: Optional[str] = None
    stripe_webhook_secret: Optional[str] = None

    # 微信支付配置
    wechat_app_id: str = ""
    wechat_mch_id: str = ""
    wechat_api_key: str = ""
    wechat_sandbox: bool = True

    # 支付宝配置
    alipay_app_id: str = ""
    alipay_private_key: str = ""
    alipay_public_key: str = ""
    alipay_sandbox: bool = True

    # 拉卡拉聚合收银台配置
    lakala_api_base_url: str = "https://test.wsmsd.cn/sit"
    lakala_api_schema: str = "LKLAPI-SHA256withRSA"
    lakala_api_version: str = "3.0"
    lakala_app_id: str = "OP00000003"
    lakala_serial_no: str = "00dfba8194c41b84cf"
    lakala_merchant_no: str = "82229007392000A"
    lakala_term_no: str = "D9296400"
    lakala_private_key_path: str = "./assets/OP00000003_private_key.pem"
    lakala_certificate_path: str = "./assets/lkl-apigw-v2.cer"
    lakala_notify_certificate_path: Optional[str] = "./assets/OP00000003_cert.cer"
    lakala_sm4_key: Optional[str] = "LHo55AjrT4aDhAIBZhb5KQ=="
    lakala_default_timeout: int = 10
    lakala_skip_signature_verification: bool = False

    # 基础URL配置
    base_url: str = "http://localhost:8000"
    default_invitation_code: str = ""
    default_admin_email: str = "admin@loom-ai.com"
    # 邮件配置
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    from_email: str = "noreply@loom-ai.com"

    # 短信服务配置
    sms_access_key: str = Field(
        default="",
        validation_alias=AliasChoices("SMS_ACCESS_KEY", "ALIBABA_CLOUD_ACCESS_KEY_ID"),
    )
    sms_access_key_secret: str = Field(
        default="",
        validation_alias=AliasChoices(
            "SMS_ACCESS_KEY_SECRET",
            "ALIBABA_CLOUD_ACCESS_KEY_SECRET",
        ),
    )
    sms_sign_name: str = "广州阳羚科技"
    sms_template_code: str = "SMS_498205525"
    sms_region: str = "cn-hangzhou"
    sms_mock_enabled: bool = False
    sms_code_valid_minutes: int = 5
    environment: str = "development"  # development or production

    # 日志配置
    log_level: str = "INFO"
    log_format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

    # CORS配置
    allowed_origins: list = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:8080",
        "https://loom-ai.com",
        "https://www.loom-ai.com",
        "https://tuyun.website",
        "https://www.tuyun.website",
    ]
    # 数据保留策略
    history_retention_days: int = 5
    oss_storage_retention_days: int = 15

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="allow",
    )

    @property
    def allowed_extensions_list(self) -> list:
        """获取允许的文件扩展名列表"""
        return [ext.strip().lower() for ext in self.allowed_extensions.split(",")]


# 创建全局配置实例
settings = Settings()
