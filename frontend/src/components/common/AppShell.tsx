"use client";

import { usePathname } from "next/navigation";
import { Sidebar } from "@/components/common/Sidebar";
import { cn } from "@/lib/utils";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isEditorRoute =
    pathname.startsWith("/projects/") && pathname !== "/projects/new";

  return (
    <div className="min-h-screen bg-background text-foreground">
      <Sidebar />
      <main className="lg:pl-60">
        <div
          className={cn(
            "mx-auto px-4 py-5 sm:px-6",
            isEditorRoute
              ? "max-w-[1720px] lg:px-6 lg:py-5"
              : "max-w-[1360px] lg:px-8 lg:py-8"
          )}
        >
          {children}
        </div>
      </main>
    </div>
  );
}
