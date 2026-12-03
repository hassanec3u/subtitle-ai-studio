import { Info } from "lucide-react";
import { cn } from "@/lib/utils";

interface PhaseNoticeProps {
  phase: string;
  title: string;
  description: string;
  className?: string;
}

export function PhaseNotice({
  phase,
  title,
  description,
  className,
}: PhaseNoticeProps) {
  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-lg border border-amber-500/20 bg-amber-500/[0.06] px-4 py-3 text-xs",
        className
      )}
    >
      <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
      <div className="space-y-0.5">
        <p className="font-medium text-amber-200">
          <span className="mr-1.5 rounded bg-amber-500/15 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-amber-300">
            {phase}
          </span>
          {title}
        </p>
        <p className="leading-relaxed text-amber-200/75">{description}</p>
      </div>
    </div>
  );
}
