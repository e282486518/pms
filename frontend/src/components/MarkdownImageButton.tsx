import { useRef, useState } from "react";
import { ImagePlus } from "lucide-react";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { Spinner } from "./ui";

const ACCEPT = "image/jpeg,image/png,image/gif,image/webp,image/bmp";

/** 上传图片到阿里云 OSS，并将 Markdown 图片语法（完整链接）插入到当前内容中。 */
export function MarkdownImageButton({
  value,
  onChange,
  label = "插入图片",
  disabled = false,
}: {
  value: string;
  onChange: (next: string) => void;
  label?: string;
  disabled?: boolean;
}) {
  const { toast } = useApp();
  const inputRef = useRef<HTMLInputElement>(null);
  const valueRef = useRef(value);
  valueRef.current = value;
  const [uploading, setUploading] = useState(false);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const selected = Array.from(files);
    setUploading(true);
    const urls: string[] = [];
    try {
      for (const file of selected) {
        if (!file.type.startsWith("image/")) {
          toast(`「${file.name}」不是图片文件`, "error");
          continue;
        }
        try {
          const res = await api.uploads.image(file);
          if (res.url) urls.push(res.url);
        } catch (err) {
          toast(errorMessage(err), "error");
        }
      }
      if (urls.length > 0) {
        const markdown = urls.map((url) => `![图片](${url})`).join("\n");
        const current = valueRef.current;
        const separator = current.trim() ? (current.endsWith("\n") ? "\n" : "\n\n") : "";
        onChange(`${current}${separator}${markdown}\n`);
      }
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  return (
    <>
      <button
        type="button"
        className="md-image-btn"
        disabled={uploading || disabled}
        onClick={() => inputRef.current?.click()}
        title="上传图片到阿里云 OSS 并以 Markdown 形式插入内容"
      >
        {uploading ? <Spinner size={12} /> : <ImagePlus size={14} />}
        {uploading ? "上传中…" : label}
      </button>
      <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden onChange={(e) => void handleFiles(e.target.files)} />
    </>
  );
}
