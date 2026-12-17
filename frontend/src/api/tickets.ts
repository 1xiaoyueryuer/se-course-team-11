import { apiClient } from "@/api/client";
import type {
  CreateTicketPayload,
  MyTicketListParams,
  StaffTicketListParams,
  StaffTicketListResponse,
  TicketDetail,
  TicketEventPayload,
  TicketEventResult,
  TicketListParams,
  TicketListResponse,
  TicketMineListResponse,
  TicketStaffDetail,
} from "@/types/api";

export async function fetchPublicTickets(params: TicketListParams): Promise<TicketListResponse> {
  const { data } = await apiClient.get<TicketListResponse>("/tickets", { params });
  return data;
}

export async function fetchMyTickets(params: MyTicketListParams): Promise<TicketMineListResponse> {
  const { data } = await apiClient.get<TicketMineListResponse>("/tickets/mine", { params });
  return data;
}

export async function fetchTicketDetail(ticketId: number): Promise<TicketDetail> {
  const { data } = await apiClient.get<TicketDetail>(`/tickets/${ticketId}`);
  return data;
}

export async function createTicket(payload: CreateTicketPayload): Promise<TicketDetail> {
  const formData = new FormData();
  formData.append("unit_id", String(payload.unit_id));
  formData.append("content", payload.content);
  if (payload.contact_phone) {
    formData.append("contact_phone", payload.contact_phone);
  }
  payload.images.forEach((image) => formData.append("images", image));
  const { data } = await apiClient.post<TicketDetail>("/tickets", formData);
  return data;
}

export async function fetchTicketImage(ticketId: number, imageId: number): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(`/tickets/${ticketId}/images/${imageId}`, {
    responseType: "blob",
  });
  return data;
}

export async function fetchStaffTickets(
  params: StaffTicketListParams,
): Promise<StaffTicketListResponse> {
  const { data } = await apiClient.get<StaffTicketListResponse>("/staff/tickets", { params });
  return data;
}

export async function fetchStaffTicketDetail(ticketId: number): Promise<TicketStaffDetail> {
  const { data } = await apiClient.get<TicketStaffDetail>(`/staff/tickets/${ticketId}`);
  return data;
}

export async function submitStaffTicketEvent(
  ticketId: number,
  payload: TicketEventPayload,
): Promise<TicketEventResult> {
  const { data } = await apiClient.post<TicketEventResult>(
    `/staff/tickets/${ticketId}/events`,
    payload,
  );
  return data;
}
