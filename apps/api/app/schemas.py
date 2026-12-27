from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

ConsentStatus = Literal["vigente", "pendiente", "sin_opt_in"]
PipelineStage = Literal["nuevo", "contactado", "cotizando", "negociando", "ganado", "perdido"]


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    color: str | None
    is_system: bool


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=4)


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    logo_url: str | None
    # Siempre la lista completa: ya no hay módulos por tipo de negocio. Se mantiene para el panel.
    modules: list[str] = []
    allowed_node_types: list[str] = []


class ModulePermissions(BaseModel):
    view: bool = False
    create: bool = False
    edit: bool = False
    delete: bool = False


class ProfilePermissions(BaseModel):
    conversations: ModulePermissions = ModulePermissions()
    crm: ModulePermissions = ModulePermissions()
    settings: ModulePermissions = ModulePermissions()
    scheduling: ModulePermissions = ModulePermissions()
    automations: ModulePermissions = ModulePermissions()


ProfileLevel = Literal["owner", "admin", "agent"]


class ProfileOut(BaseModel):
    id: str
    name: str
    level: ProfileLevel
    is_default: bool
    permissions: ProfilePermissions
    user_count: int


class ProfileCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    level: ProfileLevel
    permissions: ProfilePermissions


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    permissions: ProfilePermissions | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: EmailStr
    full_name: str | None = None
    role: str
    tenant_id: str
    tenant: TenantOut
    profile_id: str | None = None
    profile_name: str | None = None
    permissions: ProfilePermissions | None = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ConversationOut(BaseModel):
    id: str
    contact_id: str
    contact_name: str
    contact_phone: str | None
    pipeline_stage: str
    tags: list[TagOut]
    channel: str
    channel_label: str
    status: str
    segment: str
    ai_active: bool
    is_sale: bool
    needs_attention: bool
    reminder_sent: bool
    preview: str | None
    assigned_user_id: str | None
    assigned_user_email: str | None
    unread_count: int
    last_customer_message_at: datetime | None
    updated_at: datetime


class ConversationPatch(BaseModel):
    ai_active: bool | None = None
    is_sale: bool | None = None
    needs_attention: bool | None = None
    assigned_user_id: str | None = None
    status: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in ("open", "closed"):
            raise ValueError("status must be 'open' or 'closed'")
        return v


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    direction: str
    message_type: str = "text"
    message_subtype: str | None = None
    content: str
    metadata_json: str | None = None
    status: str
    sender_label: str | None
    is_ai: bool
    reply_to_id: str | None = None
    reply_to_preview: str | None = None
    created_at: datetime


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    reply_to_id: str | None = None


class ChannelConfigOut(BaseModel):
    id: str
    type: str
    display_name: str
    status: str
    configured: bool
    account_id: str | None
    waba_id: str | None = None
    webhook_url: str
    verify_token: str | None = None
    app_secret_configured: bool = False
    app_secret_own: bool = False
    meta_app_id: str | None = None
    phone_number: str | None = None
    # Instagram: vencimiento del token (ISO 8601) si se conoce.
    token_expires_at: str | None = None


class ChannelConfigRequest(BaseModel):
    access_token: str | None = Field(default=None, max_length=500)
    page_id: str | None = Field(default=None, max_length=200)
    phone_number_id: str | None = Field(default=None, max_length=200)
    waba_id: str | None = Field(default=None, max_length=200)
    app_secret: str | None = Field(default=None, max_length=200)
    verify_token: str | None = Field(default=None, max_length=200)
    # PIN de verificación en dos pasos (6 dígitos) para registrar el número de WhatsApp. No se guarda.
    two_step_pin: str | None = Field(default=None, pattern=r"^\d{6}$")


class ChannelCreateRequest(BaseModel):
    type: Literal["whatsapp", "instagram", "messenger"]
    display_name: str = Field(min_length=1, max_length=120)
    phone_number: str | None = Field(default=None, max_length=40)


class ChannelUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    phone_number: str | None = Field(default=None, max_length=40)


class ChannelPublicOut(BaseModel):
    """Lo que ve un usuario normal (sin credenciales)."""
    id: str
    type: str
    display_name: str
    status: str
    configured: bool
    phone_number: str | None = None


class WebhookInfoOut(BaseModel):
    verify_token: str
    signature_secret_configured: bool


# --- CRM ---


class PipelineStageOut(BaseModel):
    value: str
    label: str


class TagCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=20)


class TagUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=20)


class ContactListItem(BaseModel):
    id: str
    name: str
    phone_e164: str | None
    email: str | None
    city: str | None
    channels: list[str]
    tags: list[TagOut]
    consent_status: ConsentStatus
    pipeline_stage: str
    assigned_user_id: str | None
    assigned_user_name: str | None
    updated_at: datetime


class ContactListResponse(BaseModel):
    items: list[ContactListItem]
    total: int
    next_cursor: str | None


class ContactCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    document_type: str | None = Field(default=None, max_length=10)
    document_number: str | None = Field(default=None, max_length=20)
    city: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=300)


class ContactUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    document_type: str | None = Field(default=None, max_length=10)
    document_number: str | None = Field(default=None, max_length=20)
    city: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=300)
    assigned_user_id: str | None = None
    notes_summary: str | None = None
    pipeline_stage: str | None = None


class ContactDetailOut(BaseModel):
    id: str
    name: str
    phone_e164: str | None
    phone: str | None
    email: str | None
    document_type: str | None
    document_number: str | None
    city: str | None
    address: str | None
    customer_since: datetime | None
    assigned_user_id: str | None
    assigned_user_name: str | None
    notes_summary: str | None
    channels: list[str]
    tags: list[TagOut]
    consent_status: ConsentStatus
    pipeline_stage: str


class ContactNoteCreateRequest(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class ContactNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    body: str
    author_id: str
    created_at: datetime


class ConsentCreateRequest(BaseModel):
    purpose: str = Field(default="marketing_messages", max_length=40)
    channel_type: str | None = None
    status: Literal["granted", "revoked", "pending"]
    evidence: str = Field(min_length=1, max_length=300)


class ConsentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    purpose: str
    channel_type: str | None
    status: str
    evidence: str
    created_at: datetime


class BulkActionRequest(BaseModel):
    ids: list[str] = Field(min_length=1)
    action: Literal["add_tag", "remove_tag", "assign_user"]
    tag_id: str | None = None
    user_id: str | None = None


# --- C3: timeline + attributes ---


class TimelineEvent(BaseModel):
    type: Literal["conversation", "note"]
    occurred_at: datetime
    title: str
    summary: str
    link: str | None
    message_count: int | None = None


class TimelineResponse(BaseModel):
    items: list[TimelineEvent]
    next_cursor: str | None


class AttributeDefinitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    type: str


class AttributeDefinitionCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    type: Literal["text", "number", "list"] = "text"


class ContactAttributeOut(BaseModel):
    definition_id: str
    name: str
    type: str
    value: str


class ContactAttributeSetRequest(BaseModel):
    value: str = Field(min_length=1, max_length=300)


# --- C5: segments, duplicates, merge, data rights ---


class SavedSegmentOut(BaseModel):
    id: str
    name: str
    filter: dict
    shared: bool
    count: int
    created_at: datetime


class SavedSegmentCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    filter: dict
    shared: bool = False


class DuplicateGroup(BaseModel):
    match_on: Literal["phone_e164", "email"]
    match_value: str
    contacts: list[ContactListItem]


class MergeRequest(BaseModel):
    keep_id: str
    merge_ids: list[str] = Field(min_length=1)
    confirm: bool = Field(description="Debe ser true — la unificación es irreversible")


class ContactDataExport(BaseModel):
    contact: ContactDetailOut
    notes: list[ContactNoteOut]
    consents: list[ConsentOut]
    messages: list[MessageOut]


# --- User management (A2) ---

UserRole = Literal["owner", "admin", "agent"]


class UserListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: EmailStr
    role: UserRole
    is_active: bool
    profile_id: str | None = None
    profile_name: str | None = None
    created_at: datetime


class UserCreateRequest(BaseModel):
    email: EmailStr
    profile_id: str
    password: str


class UserCreateResponse(BaseModel):
    user: UserListItem


class UserUpdateRequest(BaseModel):
    profile_id: str | None = None
    is_active: bool | None = None


class PasswordResetRequest(BaseModel):
    password: str


class PasswordResetResponse(BaseModel):
    ok: bool = True


# --- Vendedor IA ---


class ApiKeyStatus(BaseModel):
    """Estado de una clave externa. Nunca incluye la clave."""
    configured: bool
    source: Literal["panel", "env"] | None = None
    last4: str | None = None


class AiSettingsOut(BaseModel):
    system_prompt: str | None
    escalation_message: str | None
    max_messages_before_escalation: int
    temperature: float
    model: str
    deepseek_api_key: ApiKeyStatus
    deepgram_api_key: ApiKeyStatus


class AiSettingsUpdateRequest(BaseModel):
    system_prompt: str | None = Field(default=None, max_length=8000)
    escalation_message: str | None = Field(default=None, max_length=500)
    max_messages_before_escalation: int | None = Field(default=None, ge=3, le=50)
    temperature: float | None = Field(default=None, ge=0, le=1)
    # None = no tocar; "" = borrar la clave del panel (vuelve a la del entorno); texto = guardar
    deepseek_api_key: str | None = Field(default=None, max_length=300)
    deepgram_api_key: str | None = Field(default=None, max_length=300)


# --- Configuración inicial (primer arranque) ---


class SetupStatusOut(BaseModel):
    needs_setup: bool


class SetupRequest(BaseModel):
    business_name: str = Field(min_length=1, max_length=160)
    full_name: str = Field(min_length=1, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


# --- WhatsApp Flows (Fase 2) ---

FlowStatus = Literal["draft", "published", "deprecated"]


class WhatsAppFlowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    channel_id: str
    name: str
    status: str
    meta_flow_id: str | None
    endpoint_uri: str | None
    created_at: datetime
    updated_at: datetime


class WhatsAppFlowCreateRequest(BaseModel):
    channel_id: str
    name: str = Field(min_length=1, max_length=200)


class WhatsAppFlowUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    flow_json: str | None = None
    endpoint_uri: str | None = Field(default=None, max_length=500)
    mode: str | None = Field(default=None, pattern="^(static|dynamic)$")
    routing_rules_json: str | None = None
    data_handler: str | None = Field(default=None, max_length=100)


class WhatsAppFlowDetailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    channel_id: str
    name: str
    status: str
    flow_json: str | None
    meta_flow_id: str | None
    endpoint_uri: str | None
    rsa_public_key: str | None
    mode: str
    routing_rules_json: str | None
    data_handler: str | None
    created_at: datetime
    updated_at: datetime


class FlowValidationResult(BaseModel):
    valid: bool
    errors: list[str] = []
    warnings: list[str] = []


# --- Conversation Flows (Automations) ---


class FlowNodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    flow_id: str
    type: str
    config_json: str | None
    position_x: float
    position_y: float


class FlowEdgeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    flow_id: str
    source_node_id: str
    source_handle: str | None
    target_node_id: str


class ConversationFlowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    status: str
    trigger_type: str
    trigger_config_json: str | None
    node_count: int = 0
    execution_count: int = 0
    created_at: datetime
    updated_at: datetime


class ConversationFlowDetailOut(ConversationFlowOut):
    nodes: list[FlowNodeOut]
    edges: list[FlowEdgeOut]


class ConversationFlowCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    trigger_type: str = Field(default="keyword", max_length=50)
    trigger_config_json: str | None = None


class ConversationFlowUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    trigger_type: str | None = Field(default=None, max_length=50)
    trigger_config_json: str | None = None


class FlowNodeCreateRequest(BaseModel):
    id: str | None = None
    type: str = Field(max_length=50)
    config_json: str | None = None
    position_x: float = 0
    position_y: float = 0


class FlowEdgeCreateRequest(BaseModel):
    source_node_id: str
    source_handle: str | None = None
    target_node_id: str


class SaveFlowCanvasRequest(BaseModel):
    nodes: list[FlowNodeCreateRequest]
    edges: list[FlowEdgeCreateRequest]


class FlowExecutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    flow_id: str
    flow_name: str = ""
    conversation_id: str
    contact_name: str = ""
    current_node_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Scheduling / Agenda
# ---------------------------------------------------------------------------

AppointmentStatus = Literal["scheduled", "confirmed", "completed", "cancelled", "no_show"]
AppointmentType = Literal["call", "visit", "meeting"]


class AppointmentCreateRequest(BaseModel):
    user_id: str
    contact_id: str | None = None
    conversation_id: str | None = None
    title: str = Field(min_length=1, max_length=300)
    appointment_type: AppointmentType = "call"
    start_at: datetime
    end_at: datetime
    notes: str | None = None
    location: str | None = None


class AppointmentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    start_at: datetime | None = None
    end_at: datetime | None = None
    status: AppointmentStatus | None = None
    notes: str | None = None
    location: str | None = None
    user_id: str | None = None


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    user_id: str
    user_email: str | None = None
    contact_id: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    title: str
    appointment_type: str
    start_at: datetime
    end_at: datetime
    status: str
    notes: str | None = None
    location: str | None = None
    booked_via: str
    created_at: datetime


class TimeBlockCreateRequest(BaseModel):
    user_id: str
    start_at: datetime
    end_at: datetime
    reason: str = "personal"
    title: str | None = None


class TimeBlockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    user_id: str
    start_at: datetime
    end_at: datetime
    reason: str
    title: str | None = None


class UserScheduleUpdate(BaseModel):
    schedule_json: str


class AvailableSlotOut(BaseModel):
    start: datetime
    end: datetime
