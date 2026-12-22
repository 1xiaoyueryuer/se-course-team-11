import { apiClient } from "@/api/client";
import type {
  KnowledgeQaDetail,
  KnowledgeQaListParams,
  KnowledgeQaListResponse,
  KnowledgeQaStats,
} from "@/types/api";

export async function fetchKnowledgeQa(
  params: KnowledgeQaListParams,
): Promise<KnowledgeQaListResponse> {
  const { data } = await apiClient.get<KnowledgeQaListResponse>("/knowledge/qa", { params });
  return data;
}

export async function fetchKnowledgeQaDetail(qaId: number): Promise<KnowledgeQaDetail> {
  const { data } = await apiClient.get<KnowledgeQaDetail>(`/knowledge/qa/${qaId}`);
  return data;
}

export async function fetchKnowledgeQaImage(qaId: number, imageId: number): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(`/knowledge/qa/${qaId}/images/${imageId}`, {
    responseType: "blob",
  });
  return data;
}

export async function fetchKnowledgeQaStats(): Promise<KnowledgeQaStats> {
  const { data } = await apiClient.get<KnowledgeQaStats>("/knowledge/stats");
  return data;
}
