import { useEffect, useState } from "react";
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

/** 简单的防抖值，用于搜索输入。 */
export function useDebounced<T>(value: T, delay = 240): T {
  const [debounced, setDebounced] = useState<T>(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}
