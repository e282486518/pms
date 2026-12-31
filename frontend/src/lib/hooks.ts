import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "./api";
import { labelOf } from "./format";
import { errorMessage, useApp } from "./store";
import type { EntityType, Meta } from "./types";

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

/* ---------------------------------- 筛选选项 ---------------------------------- */

export interface FilterOption {
  value: string;
  label: string;
}

/** 加载项目下拉选项（轻量接口，不统计进度 / 工时）；allLabel 传入时在首位追加「全部项目」。 */
export function useProjectOptions(version: number, allLabel?: string, withKey = false): FilterOption[] {
  const [projects, setProjects] = useState<{ id: number; name: string; key: string }[]>([]);
  useEffect(() => {
    let cancelled = false;
    api.projects
      .options()
      .then((res) => {
        if (!cancelled) setProjects(res.items.map((p) => ({ id: p.id, name: p.name, key: p.key })));
      })
      .catch(() => {
        if (!cancelled) setProjects([]);
      });
    return () => {
      cancelled = true;
    };
  }, [version]);
  return useMemo(() => {
    const all: FilterOption[] = allLabel ? [{ value: "all", label: allLabel }] : [];
    return all.concat(projects.map((p) => ({ value: String(p.id), label: withKey ? `${p.name}（${p.key}）` : p.name })));
  }, [projects, allLabel, withKey]);
}

/** 由 /api/meta 的枚举生成下拉选项；allLabel 传入时在首位追加「全部…」。 */
export function useEnumOptions(meta: Meta | null, group: string, enumKey: string, allLabel?: string): FilterOption[] {
  return useMemo(() => {
    const all: FilterOption[] = allLabel ? [{ value: "all", label: allLabel }] : [];
    return all.concat((meta?.enums?.[enumKey] ?? []).map((v) => ({ value: v, label: labelOf(meta, group, v) })));
  }, [meta, group, enumKey, allLabel]);
}

/** 负责人下拉选项（含内置 AI 成员）；allLabel 传入时在首位追加「全部负责人」。 */
export function useAssigneeOptions(meta: Meta | null, allLabel?: string): FilterOption[] {
  return useMemo(() => {
    const all: FilterOption[] = allLabel ? [{ value: "all", label: allLabel }] : [];
    return all.concat((meta?.users ?? []).map((u) => ({ value: String(u.id), label: u.name + (u.is_ai ? "（AI）" : "") })));
  }, [meta, allLabel]);
}

/* ---------------------------------- 服务端分页 ---------------------------------- */

interface PagedResponse {
  items: unknown[];
  total: number;
}

export interface ServerPagedListOptions {
  /** 筛选条件序列化后的键：变化时自动回到第一页并重新加载 */
  resetKey: string;
  /** 外部刷新键（如全局 version）：变化时保留当前页并重新加载 */
  reloadKey?: number | string;
  /** 为 false 时暂停加载（如详情页未激活的标签页） */
  enabled?: boolean;
  initialPageSize?: number;
}

/**
 * 服务端分页列表 Hook：统一管理 loading / fetching / error / 页码 / 每页条数 / 越界收敛。
 * fetcher 通过 ref 保存，可安全地使用内联箭头函数。
 */
export function useServerPagedList<TResponse extends PagedResponse>(
  fetcher: (args: { limit: number; offset: number }) => Promise<TResponse>,
  { resetKey, reloadKey = 0, enabled = true, initialPageSize = 20 }: ServerPagedListOptions,
) {
  const [data, setData] = useState<TResponse | null>(null);
  const [state, setState] = useState<{ resetKey: string; page: number; pageSize: number }>({
    resetKey,
    page: 1,
    pageSize: initialPageSize,
  });
  const [loading, setLoading] = useState(enabled);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const loadedRef = useRef(false);
  const seqRef = useRef(0);

  // resetKey 变化时无需 setState，直接以「第 1 页」参与本次渲染与请求
  const page = state.resetKey === resetKey ? state.page : 1;
  const pageSize = state.pageSize;
  const total = data?.total ?? 0;

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    const seq = ++seqRef.current;
    if (!loadedRef.current) setLoading(true);
    setFetching(true);
    fetcherRef
      .current({ limit: pageSize, offset: (page - 1) * pageSize })
      .then((res) => {
        if (cancelled || seq !== seqRef.current) return;
        setData(res);
        setError(null);
      })
      .catch((err) => {
        if (cancelled || seq !== seqRef.current) return;
        setError(errorMessage(err));
      })
      .finally(() => {
        if (cancelled || seq !== seqRef.current) return;
        loadedRef.current = true;
        setLoading(false);
        setFetching(false);
      });
    return () => {
      cancelled = true;
    };
  }, [resetKey, reloadKey, enabled, page, pageSize, reloadTick]);

  // 数据减少导致页码越界时收敛到最后一页
  useEffect(() => {
    const pages = Math.max(1, Math.ceil(total / pageSize));
    if (page > pages) {
      setState((prev) => ({ resetKey, page: pages, pageSize: prev.pageSize }));
    }
  }, [total, pageSize, page, resetKey]);

  const setPage = useCallback(
    (next: number) => {
      setState((prev) => ({ resetKey, page: Math.max(1, next), pageSize: prev.pageSize }));
    },
    [resetKey],
  );

  const setPageSize = useCallback(
    (size: number) => {
      setState({ resetKey, page: 1, pageSize: size });
    },
    [resetKey],
  );

  const reload = useCallback(() => setReloadTick((n) => n + 1), []);

  return {
    data,
    items: (data?.items ?? []) as TResponse["items"],
    total,
    page,
    pageSize,
    setPage,
    setPageSize,
    loading,
    fetching,
    error,
    reload,
  };
}
