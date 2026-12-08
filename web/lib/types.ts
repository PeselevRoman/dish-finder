export interface Problem {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance: string;
  code: string;
}

export interface Dish {
  id: number;
  restaurant_id: number;
  restaurant_name: string;
  name: string;
  description: string | null;
  price: number;
  cuisine: string;
  tags: Record<string, string[]>;
  photo_url: string | null;
  photo_credit: string | null;
  photo_credit_url: string | null;
}

export interface CuisineTile {
  cuisine: string;
  photo_url: string | null;
  photo_credit: string | null;
  photo_credit_url: string | null;
}

export interface Restaurant {
  id: number;
  name: string;
  cuisine: string;
}

export interface Suggestion {
  id: number;
  name: string;
  restaurant_id: number;
  restaurant_name: string;
  price: number;
  description: string | null;
  tags: Record<string, string[]>;
  reason: string;
  score: number;
}

export interface SuggestionsOut {
  suggestions: Suggestion[];
  exhausted: boolean;
  message: string | null;
  kind: "suggestions" | "question" | "rephrase";
  source: "agent" | "fallback";
  question: { tag: string; text: string; skippable?: boolean } | null;
  learning: "saved" | "failed" | "none";
  /** Dishes meeting the session requirements (shown or not) and those requirements. */
  matching?: number | null;
  required_tags?: string[];
}

export interface SessionOut {
  id: string;
  required_tags: string[];
  excluded_tags: string[];
  preferred_tags: string[];
  status: string;
}

export interface HardPref {
  id: number;
  type: "banned_restaurant" | "banned_dish" | "hated_ingredient";
  value: string;
  source: "onboarding" | "settings" | "feedback";
}

export interface Preferable {
  id: number;
  type: string;
  value: string;
  weight: number;
}

export interface Profile {
  favorites: number[];
  hard_prefs: HardPref[];
  preferables: Preferable[];
  favorite_cuisines: string[];
}

export interface EventOut {
  id: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface DebugOut {
  session_id: string;
  status: string;
  required_tags: string[];
  excluded_tags: string[];
  preferred_tags: string[];
  tag_weights: Record<string, number>;
  shown_count: number;
  asked_tags: string[];
  /** The tag of the question waiting for an answer. */
  pending_question: string | null;
  intent_text: string | null;
  agent_questions: number;
  events: EventOut[];
}
