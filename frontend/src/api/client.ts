import axios from "axios";
import type {
  CompanyItem,
  PipelineStatus,
  SummaryDetail,
  SummaryListItem,
} from "../types/marketpulse";

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "",
  timeout: 30000,
  headers: {
    "Content-Type": "application/json",
  },
});

export async function fetchCompanies(): Promise<CompanyItem[]> {
  const { data } = await apiClient.get<CompanyItem[]>("/api/companies");
  return data;
}

export async function fetchSummaries(params?: {
  symbol?: string;
  search?: string;
}): Promise<SummaryListItem[]> {
  const { data } = await apiClient.get<SummaryListItem[]>("/api/summaries", {
    params,
  });
  return data;
}

export async function fetchSummaryDetail(id: number): Promise<SummaryDetail> {
  const { data } = await apiClient.get<SummaryDetail>(`/api/summaries/${id}`);
  return data;
}

export async function fetchPipelineStatus(): Promise<PipelineStatus> {
  const { data } = await apiClient.get<PipelineStatus>("/api/pipeline/status");
  return data;
}

export async function triggerPipelineScan(lookbackDays = 7): Promise<void> {
  await apiClient.post("/api/pipeline/trigger", null, {
    params: { lookback_days: lookbackDays },
  });
}