"use client";
import { createContext, useContext } from "react";
import type { Health } from "@/lib/api";

// The active customer and demo state, fetched once by the dashboard shell.
export const WorkspaceContext = createContext<Health | null>(null);

export function useWorkspace() {
  return useContext(WorkspaceContext);
}
