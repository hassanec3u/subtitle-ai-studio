import { cn } from "@/lib/utils";

interface StatCardProps {
  label: string;
  value: number | string;
  helper?: string;
  icon: React.ReactNode;
  accentClass?: string;
}

export function StatCard({
  label,
  value,
  helper,
  icon,
  accentClass,
}: StatCardProps) {
  return (
    <div className="rounded-lg border border-border bg-card p-4 transition-colors duration-150 hover:border-zinc-700/80">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">
          {label}
        </span>
        <div
          className={cn(
            "flex h-7 w-7 items-center justify-center rounded-md border border-border bg-secondary/70 text-muted-foreground",
            accentClass
          )}
        >
          {icon}
        </div>
      </div>
      <div className="mt-3 flex items-baseline justify-between gap-2">
        <p className="font-mono text-2xl font-semibold tracking-tight text-foreground">
          {value}
        </p>
        {helper && (
          <span className="text-[11px] text-muted-foreground">{helper}</span>
        )}
      </div>
    </div>
  );
}
