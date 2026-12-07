// Mirrors backend/app/schemas.py. Keep in sync when the API contract changes.

export type SourceCategory =
  | "faa_regulation"
  | "airworthiness_directive"
  | "ntsb_report"
  | "safety_publication"
  | "maintenance_reference"
  | "other";

export const CATEGORY_LABELS: Record<SourceCategory, string> = {
  faa_regulation: "FAA regulation",
  airworthiness_directive: "Airworthiness directive",
  ntsb_report: "NTSB report",
  safety_publication: "Safety publication",
  maintenance_reference: "Maintenance reference",
  other: "Other",
};

export type VersionStatus = "queued" | "processing" | "ready" | "failed";

export interface Version {
  id: string;
  version_number: number;
  filename: string;
  sha256: string;
  size_bytes: number;
  page_count: number | null;
  status: VersionStatus;
  /** processing, but the worker stopped mid-job */
  stalled?: boolean;
  error: string | null;
  attempts: number;
  source_url: string | null;
  extracted_metadata: {
    identifiers?: string[];
    revision?: string | null;
    effective_date?: string | null;
    detected_category?: SourceCategory;
    chunk_count?: number;
    empty_pages?: number[];
    embedding_provider?: string;
  };
  created_at: string;
  processed_at: string | null;
}

export interface DocumentRecord {
  id: string;
  title: string;
  category: SourceCategory;
  identifier: string | null;
  created_at: string;
  versions: Version[];
}

export interface Page {
  page_number: number;
  text: string;
}

export interface Passage {
  chunk_id: number;
  document_id: string;
  version_id: string;
  document_title: string;
  document_identifier: string | null;
  category: SourceCategory;
  page_number: number;
  start_char: number;
  end_char: number;
  heading: string | null;
  text: string;
  score: number;
  ranks: Record<string, number | null>;
}

export interface SearchResponse {
  query_identifiers: string[];
  channels: string[];
  timings_ms: Record<string, number>;
  passages: Passage[];
}

export interface Citation {
  source_id: string;
  quote: string;
  document_id: string;
  version_id: string;
  document_title: string;
  document_identifier: string | null;
  page_number: number;
}

export type StatementKind = "documented" | "interpretation" | "not_established";

export interface Statement {
  kind: StatementKind;
  text: string;
  citations: Citation[];
}

export interface AnswerPayload {
  insufficient_evidence: boolean;
  statements: Statement[];
  removed_statements: { text: string; reason: string }[];
  verification: { citations_proposed: number; citations_verified: number; statements_removed: number };
  retrieval: {
    standalone_query: string;
    query_identifiers: string[];
    channels: string[];
    timings_ms: Record<string, number>;
    sources: {
      source_id: string;
      document_id: string;
      document_title: string;
      page_number: number;
      score: number;
      ranks: Record<string, number | null>;
      used: boolean;
      flags?: string[];
    }[];
  };
  security?: { flagged_sources: string[] };
  llm: { provider: string; model: string };
  latency_ms: number;
}

export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  payload: AnswerPayload | Record<string, never>;
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationSummary extends Conversation {
  question_count: number;
  cited_documents: string[];
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export interface EvidenceTarget {
  documentId: string;
  versionId?: string;
  page: number;
  quote?: string;
}
