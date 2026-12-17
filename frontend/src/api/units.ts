import { apiClient } from "@/api/client";
import type { Unit, UnitListResponse, UnitType } from "@/types/api";

export async function fetchUnits(unitType?: UnitType): Promise<Unit[]> {
  const { data } = await apiClient.get<UnitListResponse>("/units", {
    params: unitType ? { unit_type: unitType } : undefined,
  });
  return data.items;
}
