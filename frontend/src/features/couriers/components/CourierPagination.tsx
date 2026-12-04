"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";

const PAGE_SIZE = 6;

export function useCourierPage<T>(rows: readonly T[], filterKey: string) {
  const [selection, setSelection] = useState({ filterKey, page: 1 });
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  if (selection.filterKey !== filterKey) {
    setSelection({ filterKey, page: 1 });
  }
  const page = selection.filterKey === filterKey ? Math.min(selection.page, pages) : 1;
  const start = (page - 1) * PAGE_SIZE;
  return {
    items: rows.slice(start, start + PAGE_SIZE),
    page, pages,
    onPageChange: (next: number) => setSelection({ filterKey, page: next }),
  };
}

export function CourierPagination({ page, pages, onPageChange, label }: {
  page: number;
  pages: number;
  onPageChange: (page: number) => void;
  label: string;
}) {
  if (pages <= 1) return null;
  return (
    <nav aria-label={label} className="mt-4 flex items-center justify-end gap-3">
      <Button type="button" variant="outline" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>Previous</Button>
      <span className="text-sm" aria-live="polite">Page {page} of {pages}</span>
      <Button type="button" variant="outline" disabled={page >= pages} onClick={() => onPageChange(page + 1)}>Next</Button>
    </nav>
  );
}
