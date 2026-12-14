export type ChatRole = "user" | "assistant";
export type UiLanguage = "en" | "roman_ur";

export interface HistoryTurnOut {
  text: string;
  role: ChatRole;
  act?: string | null;
}
export interface ChatRequest {
  message: string;
  history: HistoryTurnOut[];
  dismissed_insights?: string[];
}
export interface Insight {
  key: string;
  question: string;
  evidence: string[];
}
export interface ChatReply {
  reply: string;
  language: string;
  strategy: string;
  emotion: string | null;
  confidence: number;
  is_crisis: boolean;
  used_fallback: boolean;
  nuances: string[];
  insights: Insight[];
  dialogue_act: string | null;
}
export interface OpenerRequest {
  language: UiLanguage;
  recent_topics?: string[];
  seed_index?: number;
}
export interface OpenerReply {
  opener: string | null;
  language: string;
  seeds_version: string;
  source: "seed" | "none";
}
export interface MoodTrendPoint {
  day?: string;
  average_mood?: number;
  count?: number;
}
export interface MoodTrends {
  window?: string;
  window_days?: number;
  points: MoodTrendPoint[];
}
export interface MemoryItem {
  id: string;
  content: string;
}
export interface MemoryList {
  items: MemoryItem[];
}
export interface CrisisResource {
  id: string;
  name: string;
  phone: string | null;
  url: string | null;
  notes?: string | null;
}
export interface CrisisResources {
  resources: CrisisResource[];
}