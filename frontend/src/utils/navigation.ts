import type { Role } from "@/types/api";

export function homeRouteName(role: Role | null): "staff-tickets" | "student-tickets" {
  return role === "staff" ? "staff-tickets" : "student-tickets";
}

export function safeInternalPath(value: unknown): string | null {
  if (typeof value !== "string") {
    return null;
  }
  if (!value.startsWith("/") || value.startsWith("//")) {
    return null;
  }
  return value;
}
