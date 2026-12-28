import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useApp } from "./store";
import type { EntityType } from "./types";

/** 读取 URL 中的 ?open=ID 并打开对应详情抽屉，随后清理查询参数，支持重复打开同一条目。 */
export function useOpenFromQuery(type: EntityType) {
  const [searchParams, setSearchParams] = useSearchParams();
  const { openDrawer } = useApp();
  useEffect(() => {
    const raw = searchParams.get("open");
    if (raw && /^\d+$/.test(raw)) {
      openDrawer(type, Number(raw));
      const next = new URLSearchParams(searchParams);
      next.delete("open");
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams, type, openDrawer]);
}

/** 客户端分页：默认每页 20 条，支持 20/50/100；resetDeps 变化时回到第一页。 */
export function usePagedList<T>(items: T[], resetDeps: unknown[], initialSize = 20) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSizeState] = useState(initialSize);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => {
    setPage(1);
  }, resetDeps);

  const pages = Math.max(1, Math.ceil(items.length / pageSize));
  const current = Math.min(Math.max(1, page), pages);

  useEffect(() => {
    if (page > pages) setPage(pages);
  }, [page, pages]);

  const paged = useMemo(() => items.slice((current - 1) * pageSize, current * pageSize), [items, current, pageSize]);

  return {
    page: current,
    pageSize,
    total: items.length,
    paged,
    setPage,
    setPageSize: (n: number) => {
      setPageSizeState(n);
      setPage(1);
    },
  };
}

/** 简单的防抖值，用于搜索输入。 */
export function useDebounced<T>(value: T, delay = 240): T {
  const [debounced, setDebounced] = useState<T>(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}
