export interface ApiResponse<T = any> {
  code: number
  message: string
  data: T
}

export interface User {
  id: number
  username: string
  email: string
  nickname: string
  role: string
  status: string
  is_verified: boolean
  major: string
  target_position: string
  target_city: string
  current_stage: string
  skills?: string[]
  persona?: any
  persona_events?: any[]
  created_at: string
  last_login_at: string
}

export interface DashboardStats {
  total_users: number
  active_users_today: number
  total_jobs: number
  total_articles: number
  total_chat_messages: number
  pending_moderation: number
  total_agents: number
  active_collections: number
}

export interface DataSource {
  id: number
  name: string
  url: string
  scraper_type: string
  frequency: string
  status: string
  last_run_at: string
  next_due_at?: string | null
  proxy_mode?: string
  relay_mode?: string
  network_profile?: string | null
  has_scraper_recipe?: boolean
  cooldown_until?: string | null
  consecutive_timeout_count?: number
  last_failure_reason?: string
  last_fetch_via?: string
  created_at: string
}

export interface Agent {
  id: number
  name: string
  role_type: string
  system_prompt: string
  skills: string[]
  status: string
  model: string
  created_at: string
}

export interface ModerationRecord {
  id: number
  message_id: number
  risk_level: string
  risk_category: string
  analysis: string
  reviewed: boolean
  action_taken: string
  created_at: string
}

export interface ChatRoom {
  id: number
  name: string
  description: string
  room_type: string
  tags: string[]
  member_count: number
  is_active: boolean
  created_at: string
}

export interface ChatMessage {
  id: number
  room_id: number
  user_id: number
  username: string
  nickname: string
  content: string
  created_at: string
}
