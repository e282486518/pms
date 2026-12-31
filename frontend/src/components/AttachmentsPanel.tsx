import { useCallback, useEffect, useRef, useState } from "react";
import { Download, Paperclip, Trash2, Upload } from "lucide-react";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { timeAgo } from "../lib/format";
import type { Attachment, EntityType } from "../lib/types";
import { Spinner } from "./ui";

const ACCEPT =
  ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.md,.csv,.json,.zip,.rar,.7z,.gz,.tar,.png,.jpg,.jpeg,.gif,.webp,.bmp,.mp4,.mov,.mp3,.wav";

function formatSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** 实体附件面板：上传到阿里云 OSS、列表展示、下载（服务端代理保留原文件名）与删除。 */
export function AttachmentsPanel({
  entityType,
  entityId,
  className = "drawer-section",
}: {
  entityType: EntityType;
  entityId: number;
  className?: string;
}) {
  const { toast, askConfirm } = useApp();
  const inputRef = useRef<HTMLInputElement>(null);
  const [items, setItems] = useState<Attachment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.attachments.list(entityType, entityId);
      setItems(res.items);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [entityType, entityId]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const selected = Array.from(files);
    setUploading(true);
    let uploaded = 0;
    try {
      for (const file of selected) {
        try {
          await api.attachments.upload(entityType, entityId, file);
          uploaded += 1;
        } catch (err) {
          toast(`「${file.name}」：${errorMessage(err)}`, "error");
        }
      }
      if (uploaded > 0) {
        toast(`已上传 ${uploaded} 个附件`);
        await load();
      }
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const download = async (attachment: Attachment) => {
    setBusyId(attachment.id);
    try {
      await api.attachments.download(attachment.id, attachment.name);
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const remove = (attachment: Attachment) => {
    askConfirm({
      title: `删除附件「${attachment.name}」？`,
      description: "删除后其他成员将无法再下载该附件，且无法恢复。",
      confirmText: "删除附件",
      danger: true,
      onConfirm: async () => {
        await api.attachments.remove(attachment.id);
        toast(`附件「${attachment.name}」已删除`);
        await load();
      },
    });
  };

  return (
    <div className={`attachments-panel ${className}`}>
      <div className="drawer-section-head">
        <div className="drawer-section-title">
          <Paperclip size={14} /> 附件 {items.length > 0 && <span className="card-count">{items.length}</span>}
        </div>
        <button
          type="button"
          className="text-link accent attachment-upload-btn"
          disabled={uploading}
          onClick={() => inputRef.current?.click()}
          title="上传附件到阿里云 OSS（单文件最大 50MB）"
        >
          {uploading ? <Spinner size={12} /> : <Upload size={13} />}
          {uploading ? "上传中…" : "上传附件"}
        </button>
        <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden onChange={(e) => void handleFiles(e.target.files)} />
      </div>
      {loading ? (
        <div className="drawer-empty-inline">正在加载附件…</div>
      ) : error ? (
        <div className="drawer-empty-inline" style={{ color: "var(--red)" }}>
          {error}
        </div>
      ) : items.length === 0 ? (
        <div className="drawer-empty-inline">暂无附件。支持 pdf / Office / 压缩包 / 文本 / 图片等，单文件最大 50MB。</div>
      ) : (
        <div className="attachment-list">
          {items.map((a) => (
            <div key={a.id} className="attachment-item">
              <span className="attachment-icon">
                <Paperclip size={14} />
              </span>
              <div className="attachment-info">
                <span className="attachment-name" title={a.name}>
                  {a.name}
                </span>
                <span className="attachment-meta">
                  {formatSize(a.size)} · {a.uploader?.name ?? "系统"} · {timeAgo(a.created_at)}
                </span>
              </div>
              <div className="attachment-actions">
                <button
                  type="button"
                  className="icon-btn sm bordered"
                  title="下载附件"
                  aria-label={`下载附件 ${a.name}`}
                  disabled={busyId === a.id}
                  onClick={() => void download(a)}
                >
                  {busyId === a.id ? <Spinner size={12} /> : <Download size={13} />}
                </button>
                <button type="button" className="icon-btn sm" title="删除附件" aria-label={`删除附件 ${a.name}`} onClick={() => remove(a)}>
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
