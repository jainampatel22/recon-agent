"use client";
import { useEffect, useState } from "react";

const KEY = "reviewer";
const EVENT = "reviewer-change";

export function useReviewer() {
  const [name, setName] = useState("Asha (finance)");
  useEffect(() => {
    const saved = window.localStorage.getItem(KEY);
    if (saved) setName(saved);
    const onChange = (e: Event) => setName((e as CustomEvent<string>).detail);
    window.addEventListener(EVENT, onChange);
    return () => window.removeEventListener(EVENT, onChange);
  }, []);
  const update = (v: string) => {
    setName(v);
    window.localStorage.setItem(KEY, v);
    window.dispatchEvent(new CustomEvent(EVENT, { detail: v }));
  };
  return [name, update] as const;
}
