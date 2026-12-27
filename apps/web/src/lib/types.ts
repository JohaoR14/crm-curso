export type ChannelType = 'whatsapp' | 'instagram' | 'messenger';

export type Tenant = {
  name: string;
  logo_url: string | null;
};

export type ModulePermissions = {
  view: boolean;
  create: boolean;
  edit: boolean;
  delete: boolean;
};

export type ProfilePermissions = {
  conversations: ModulePermissions;
  crm: ModulePermissions;
  settings: ModulePermissions;
  scheduling: ModulePermissions;
  /** Automatizaciones y WhatsApp Flows. Perfiles antiguos pueden no traerlo. */
  automations?: ModulePermissions;
};

export type ProfileLevel = 'owner' | 'admin' | 'agent';

export type Profile = {
  id: string;
  name: string;
  level: ProfileLevel;
  is_default: boolean;
  permissions: ProfilePermissions;
  user_count: number;
};

export type User = {
  id: string;
  email: string;
  role: 'owner' | 'admin' | 'agent';
  tenant_id: string;
  tenant: Tenant;
  profile_id: string | null;
  profile_name: string | null;
  permissions: ProfilePermissions | null;
};

export type Conversation = {
  id: string;
  contact_id: string;
  contact_name: string;
  contact_phone: string | null;
  pipeline_stage: PipelineStage;
  tags: Tag[];
  channel: ChannelType;
  channel_label: string;
  status: string;
  segment: 'cold' | 'warm' | 'hot';
  ai_active: boolean;
  is_sale: boolean;
  needs_attention: boolean;
  assigned_user_id: string | null;
  assigned_user_email: string | null;
  reminder_sent: boolean;
  preview: string | null;
  unread_count: number;
  last_customer_message_at: string | null;
  updated_at: string;
};

export type ConversationPatch = Partial<Pick<Conversation, 'ai_active' | 'is_sale' | 'needs_attention' | 'assigned_user_id' | 'status'>>;

export type Message = {
  id: string;
  direction: 'inbound' | 'outbound';
  message_type?: string;
  message_subtype?: string | null;
  content: string;
  metadata_json?: string | null;
  status: string;
  sender_label: string | null;
  is_ai: boolean;
  reply_to_id: string | null;
  reply_to_preview: string | null;
  created_at: string;
};

export type ConversationStatusFilter = 'all' | 'sales' | 'unattended' | 'reminders' | 'closed';
export type ChannelFilter = 'all' | ChannelType | string;

export type ChannelPublic = {
  id: string;
  type: ChannelType;
  display_name: string;
  status: string;
  configured: boolean;
  phone_number: string | null;
};

export type ChannelConfig = {
  id: string;
  type: ChannelType;
  display_name: string;
  status: string;
  configured: boolean;
  account_id: string | null;
  waba_id: string | null;
  webhook_url: string;
  verify_token: string | null;
  app_secret_configured?: boolean;
  app_secret_own?: boolean;
  /** Instagram: vencimiento del token (ISO), si se conoce. */
  token_expires_at?: string | null;
};

export type ChannelConfigRequest = {
  access_token: string;
  page_id?: string;
  phone_number_id?: string;
  waba_id?: string;
  app_secret?: string;
  verify_token?: string;
  /** WhatsApp: PIN de verificación en dos pasos (6 dígitos) para registrar el número. No se guarda. */
  two_step_pin?: string;
};

export type WebhookInfo = {
  verify_token: string;
  signature_secret_configured: boolean;
};

// --- CRM ---

export type Tag = {
  id: string;
  name: string;
  color: string | null;
  is_system: boolean;
};

export type ConsentStatus = 'vigente' | 'pendiente' | 'sin_opt_in';

export type ContactListItem = {
  id: string;
  name: string;
  phone_e164: string | null;
  email: string | null;
  city: string | null;
  channels: ChannelType[];
  tags: Tag[];
  consent_status: ConsentStatus;
  pipeline_stage: PipelineStage;
  assigned_user_id: string | null;
  assigned_user_name: string | null;
  updated_at: string;
};

export type ContactListResponse = {
  items: ContactListItem[];
  total: number;
  next_cursor: string | null;
};

export type ContactFilters = {
  q?: string;
  tag_id?: string;
  channel?: ChannelType;
  consent_status?: ConsentStatus;
  pipeline_stage?: PipelineStage;
};

export type ContactCreateRequest = {
  name: string;
  phone?: string;
  email?: string;
  document_type?: string;
  document_number?: string;
  city?: string;
  address?: string;
};

export type BulkAction = 'add_tag' | 'remove_tag' | 'assign_user';

export type BulkActionRequest = {
  ids: string[];
  action: BulkAction;
  tag_id?: string;
  user_id?: string;
};

export type PipelineStage = 'nuevo' | 'contactado' | 'cotizando' | 'negociando' | 'ganado' | 'perdido';

export type ContactDetail = {
  id: string;
  name: string;
  phone_e164: string | null;
  phone: string | null;
  email: string | null;
  document_type: string | null;
  document_number: string | null;
  city: string | null;
  address: string | null;
  customer_since: string | null;
  assigned_user_id: string | null;
  assigned_user_name: string | null;
  notes_summary: string | null;
  channels: ChannelType[];
  tags: Tag[];
  consent_status: ConsentStatus;
  pipeline_stage: PipelineStage;
};

export type ContactUpdateRequest = Partial<{
  name: string;
  phone: string;
  email: string;
  document_type: string;
  document_number: string;
  city: string;
  address: string;
  assigned_user_id: string;
  notes_summary: string;
  pipeline_stage: PipelineStage;
}>;

export type ContactNote = {
  id: string;
  body: string;
  author_id: string;
  created_at: string;
};

export type Consent = {
  id: string;
  purpose: string;
  channel_type: string | null;
  status: string;
  evidence: string;
  created_at: string;
};

export type TimelineEvent = {
  type: 'conversation' | 'note';
  occurred_at: string;
  title: string;
  summary: string;
  link: string | null;
  message_count: number | null;
};

export type TimelineFilter = 'all' | 'conversations';

export type AttributeDefinition = {
  id: string;
  name: string;
  type: 'text' | 'number' | 'list';
};

export type ContactAttribute = {
  definition_id: string;
  name: string;
  type: string;
  value: string;
};

// --- CRM C5 ---

export type SavedSegment = {
  id: string;
  name: string;
  filter: ContactFilters;
  shared: boolean;
  count: number;
  created_at: string;
};

export type DuplicateGroup = {
  match_on: 'phone_e164' | 'email';
  match_value: string;
  contacts: ContactListItem[];
};

// --- Usuarios (A2) ---

export type UserRole = 'owner' | 'admin' | 'agent';

export type UserListItem = {
  id: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  profile_id: string | null;
  profile_name: string | null;
  created_at: string;
};

export type UserCreateRequest = {
  email: string;
  profile_id: string;
  password: string;
};

export type UserCreateResponse = {
  user: UserListItem;
};

export type UserUpdateRequest = Partial<{ profile_id: string; is_active: boolean }>;

// --- WhatsApp Flows ---

export type WhatsAppFlow = {
  id: string;
  channel_id: string;
  name: string;
  status: string;
  meta_flow_id: string | null;
  endpoint_uri: string | null;
  created_at: string;
  updated_at: string;
};

export type WhatsAppFlowDetail = WhatsAppFlow & {
  flow_json: string | null;
  rsa_public_key: string | null;
  mode: string;
  routing_rules_json: string | null;
};

export type FlowValidationResult = {
  valid: boolean;
  errors: string[];
  warnings: string[];
};

export type FlowComponent = {
  type: string;
  category: string;
  label: string;
  properties: { name: string; type: string; required: boolean; max_length: number | null; enum: string[] | null }[];
  children_allowed: boolean;
  max_per_screen: number | null;
};

// --- Automations (Conversation Flows) ---

export type ConversationFlow = {
  id: string;
  name: string;
  status: 'draft' | 'active' | 'paused';
  trigger_type: string;
  trigger_config_json: string | null;
  node_count: number;
  execution_count: number;
  created_at: string;
  updated_at: string;
};

export type ConversationFlowDetail = ConversationFlow & {
  nodes: FlowNode[];
  edges: FlowEdge[];
};

export type FlowNode = {
  id: string;
  flow_id: string;
  type: string;
  config_json: string;
  position_x: number;
  position_y: number;
};

export type FlowEdge = {
  id: string;
  flow_id: string;
  source_node_id: string;
  source_handle: string | null;
  target_node_id: string;
};

export type FlowExecution = {
  id: string;
  flow_id: string;
  flow_name: string;
  conversation_id: string;
  contact_name: string;
  current_node_id: string | null;
  status: 'running' | 'waiting' | 'completed' | 'failed' | 'expired';
  created_at: string;
  updated_at: string;
};

// --- Reportes ---

export type DashboardData = {
  start: string;
  end: string;
  crm: {
    funnel: Record<string, number>;
    conversion_rate: number;
    new_contacts: number;
    new_contacts_daily: { date: string; count: number }[];
    by_city: { city: string; count: number }[];
    by_channel: { channel: string; count: number }[];
  };
  agents: {
    conversations_handled: { email: string; total: number; closed: number }[];
    contacts_assigned: { email: string; total: number; ganados: number }[];
  };
  messaging: {
    total_messages: number;
    inbound: number;
    outbound: number;
    ai_messages: number;
    human_messages: number;
    by_channel: Record<string, number>;
    unattended: number;
  };
};

// --- Scheduling ---

export type AppointmentStatus = 'scheduled' | 'confirmed' | 'completed' | 'cancelled' | 'no_show';
export type AppointmentType = 'call' | 'visit' | 'meeting';

export type Appointment = {
  id: string;
  user_id: string;
  user_email?: string;
  contact_id?: string;
  contact_name?: string;
  contact_phone?: string;
  title: string;
  appointment_type: AppointmentType;
  start_at: string;
  end_at: string;
  status: AppointmentStatus;
  notes?: string;
  location?: string;
  property_id?: string;
  booked_via: string;
  created_at: string;
};

export type TimeBlock = {
  id: string;
  user_id: string;
  start_at: string;
  end_at: string;
  reason: string;
  title?: string;
};

export type AvailableSlot = {
  start: string;
  end: string;
};

// --- Plantillas de WhatsApp ---

export type TemplateField = { key: string; label: string; example: string };

export type MessageTemplate = {
  id: string;
  channel_id: string;
  name: string;
  language: string;
  category: string;
  status: string;
  components: unknown[];
  meta_template_id: string | null;
  body_text: string;
  fields: TemplateField[];
};
