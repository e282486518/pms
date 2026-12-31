import { MarkDownRenderer } from "@openuidev/react-ui/MarkDownRenderer";
import remarkGfm from "remark-gfm";

/** Markdown 渲染：独立模块便于随详情 / 抽屉按需加载，不进入首屏主包。 */
export function Markdown({ text, className = "" }: { text: string; className?: string }) {
  return (
    <div className={`md-body ${className}`}>
      <MarkDownRenderer textMarkdown={text} variant="clear" options={{ remarkPlugins: [remarkGfm] }} />
    </div>
  );
}
