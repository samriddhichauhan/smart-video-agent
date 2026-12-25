// Mirrors api/schemas.py.
export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  refresh_expires_at: string;
}
export interface Page<T> { items: T[]; total: number; limit: number; offset: number }
export interface User { id: string; email: string; display_name: string | null; created_at: string }

export type JobStatus = "queued" | "running" | "succeeded" | "failed";
export type JobType = "video" | "transcription" | "translation" | "summary" | "quiz" | "study_guide";
export type Difficulty = "easy" | "medium" | "hard";
export interface JobInput {
  url?: string;
  video_id?: string; // YouTube id
  translate?: boolean;
  summarize?: boolean;
  quiz?: boolean;
  study_guide?: boolean;
  target_words?: number;
  difficulty?: Difficulty;
  transcript_id?: string;
}
export interface Job {
  job_id: string;
  type: JobType;
  status: JobStatus;
  stage: string;
  input: JobInput;
  error: { code: string; message: string } | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  video_id: string | null;
  transcript_id: string | null;
  summary_id: string | null;
  quiz_id: string | null;
  study_guide_id: string | null;
}
export interface JobAccepted { job_id: string; status: JobStatus }

export interface Video {
  id: string;
  youtube_video_id: string;
  url: string;
  title: string | null;
  channel: string | null;
  duration_seconds: number | null;
  created_at: string;
}
export interface TranscriptInfo {
  id: string;
  video_id: string;
  language: string | null;
  is_translation: boolean;
  word_count: number;
  created_at: string;
}
export interface VideoDetail extends Video { transcripts: TranscriptInfo[] }
export interface Segment { position: number; start_seconds: number; end_seconds: number; text: string }
export interface Transcript extends TranscriptInfo { text: string; segments: Segment[] }
export interface Summary {
  id: string;
  video_id: string | null;
  transcript_id: string | null;
  content: string;
  target_words: number | null; // null: the standard summary
  created_at: string;
}
export interface QuizInfo {
  id: string;
  video_id: string | null;
  title: string | null;
  difficulty: Difficulty | null; // null: made before levels existed
  created_at: string;
}
export interface Question { id: string; position: number; prompt: string; options: string[] }
export interface Quiz extends QuizInfo { transcript_id: string | null; questions: Question[]; raw_text: string }
export interface Attempt {
  id: string;
  quiz_id: string;
  score: number;
  total: number;
  answers: (number | null)[];
  created_at: string;
}
export interface AttemptResult extends Attempt {
  results: {
    question_id: string; chosen_option: number | null; correct_option: number; is_correct: boolean; explanation: string | null;
  }[];
}
export type Rating = "again" | "good" | "easy";
export interface Flashcard {
  id: string;
  position: number;
  front: string;
  back: string;
  box: number;
  review_count: number;
  due_at: string;
  due: boolean;
  next_minutes: Record<Rating, number>;
}
export interface StudyGuide {
  id: string;
  video_id: string;
  transcript_id: string;
  chapters: { title: string; start_seconds: number | null; summary: string }[];
  takeaways: string[];
  notes: { heading: string; points: string[] }[];
  definitions: { term: string; definition: string }[];
  formulas: { name: string; formula: string; explanation: string }[];
  flashcards: Flashcard[];
  created_at: string;
}
export interface ActivityDay { date: string; cards: number; questions: number }
export interface VideoProgress {
  video_id: string;
  title: string | null;
  youtube_video_id: string;
  cards_total: number;
  cards_due: number;
  cards_mastered: number;
  quiz_attempts: number;
  best_percent: number | null;
}
export interface Progress {
  streak_days: number;
  cards_total: number;
  cards_due: number;
  cards_mastered: number;
  quiz_attempts: number;
  average_percent: number | null;
  activity: ActivityDay[];
  levels: { difficulty: Difficulty; attempts: number; average_percent: number }[];
  videos: VideoProgress[];
}
export interface SavedVideo { id: string; video_id: string; note: string | null; created_at: string; video: Video }
export interface ChatSession { id: string; video_id: string; title: string | null; updated_at: string }
export interface Citation { n: number; start_seconds: number | null; quote: string }
export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations: Citation[] | null;
  grounding: "grounded" | "unverified" | "not_found" | null;
  created_at: string;
}
