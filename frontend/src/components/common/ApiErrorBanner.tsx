import { AlertCircle, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";

interface ApiErrorBannerProps {
  title?: string;
  message: string;
  onRetry?: () => void;
}

export function ApiErrorBanner({
  title = "Erreur",
  message,
  onRetry,
}: ApiErrorBannerProps) {
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-rose-500/25 bg-rose-500/[0.07] px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-2.5 text-xs text-rose-200">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
        <div>
          <p className="font-medium text-rose-200">{title}</p>
          <p className="mt-0.5 text-rose-200/75">{message}</p>
        </div>
      </div>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="h-3.5 w-3.5" />
          Réessayer
        </Button>
      )}
    </div>
  );
}
