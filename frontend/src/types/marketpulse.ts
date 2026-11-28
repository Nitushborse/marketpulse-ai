export interface SegmentPerformance {
  segment: string;
  notes: string;
}

export interface KeyMetric {
  metric: string;
  value: string;
  context: string;
}

export interface NotableQA {
  question: string;
  answer: string;
  asked_by: string;
}

export interface ConcallSummaryJson {
  company: string;
  scrip_code: string;
  nse_symbol: string;
  quarter: string;
  call_date: string;
  source: string;
  source_url: string;
  management_tone: string;
  tldr: string[];
  management_commentary: string[];
  guidance: string[];
  segment_performance: SegmentPerformance[];
  key_metrics: KeyMetric[];
  notable_qa: NotableQA[];
  risks: string[];
  deduplication_key: string;
  model_used: string;
  generated_at: string;
}

export interface CompanyItem {
  id: number;
  name: string;
  symbol: string;
  exchange: string;
  sector: string | null;
  summary_count: number;
  latest_quarter: string | null;
  latest_summary_at: string | null;
}

export interface SummaryListItem {
  id: number;
  company_id: number;
  company_name: string;
  symbol: string;
  sector: string | null;
  exchange: string;
  quarter: string;
  financial_year: string | null;
  call_date: string;
  management_tone: string;
  model_name: string;
  source_url: string;
  page_count: number | null;
  tldr: string[];
  created_at: string;
}

export interface SummaryDetail extends SummaryListItem {
  summary_json: ConcallSummaryJson;
  summary_markdown: string;
}

export interface PipelineStatus {
  running: boolean;
  poll_interval_seconds: number;
  active_ws_clients: number;
  last_run_at: string | null;
  last_error: string | null;
}