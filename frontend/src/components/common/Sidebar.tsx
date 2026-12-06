"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Captions,
  Cpu,
  FolderKanban,
  FolderOpen,
  HardDrive,
  History,
  LayoutDashboard,
  Menu,
  PlusCircle,
  Settings,
  X,
} from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/utils";
import { useApiHealth } from "@/hooks/use-api-health";

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  matchExact?: boolean;
}

const PRIMARY_NAV: NavItem[] = [
  { label: "Dashboard", href: "/", icon: LayoutDashboard, matchExact: true },
  { label: "Séries & Dossiers", href: "/series", icon: FolderOpen },
  { label: "Bibliothèque Vidéos", href: "/library", icon: HardDrive },
  { label: "Mes projets", href: "/projects", icon: FolderKanban, matchExact: true },
  { label: "Nouveau projet", href: "/projects/new", icon: PlusCircle, matchExact: true },
  { label: "Analytique & Coûts", href: "/analytics", icon: BarChart3 },
  { label: "Historique", href: "/history", icon: History },
];

const SYSTEM_NAV: NavItem[] = [
  { label: "Moteurs IA", href: "/providers", icon: Cpu },
  { label: "Paramètres", href: "/settings", icon: Settings },
];

function NavSection({
  title,
  items,
  pathname,
  onNavigate,
}: {
  title: string;
  items: NavItem[];
  pathname: string;
  onNavigate?: () => void;
}) {
  return (
    <div className="space-y-1">
      <p className="px-2.5 pb-1 text-[11px] font-medium uppercase tracking-wider text-muted-foreground/70">
        {title}
      </p>
      {items.map((item) => {
        const isActive = item.matchExact
          ? pathname === item.href
          : pathname === item.href || pathname.startsWith(`${item.href}/`);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            className={cn(
              "group flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors duration-150",
              isActive
                ? "bg-accent text-foreground shadow-[inset_0_0_0_1px_hsl(var(--border))]"
                : "text-muted-foreground hover:bg-accent/50 hover:text-foreground"
            )}
          >
            <Icon
              className={cn(
                "h-4 w-4 transition-colors",
                isActive
                  ? "text-primary"
                  : "text-muted-foreground group-hover:text-foreground"
              )}
            />
            <span>{item.label}</span>
          </Link>
        );
      })}
    </div>
  );
}

export function Sidebar() {
  const pathname = usePathname();
  const { health, offline } = useApiHealth();
  const [mobileOpen, setMobileOpen] = useState(false);

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-sidebar">
      <div>
        {/* Brand header */}
        <div className="flex h-14 items-center justify-between border-b border-sidebar-border px-4">
          <Link
            href="/"
            className="flex items-center gap-2.5"
            onClick={() => setMobileOpen(false)}
          >
            <div className="flex h-7 w-7 items-center justify-center rounded-md border border-primary/40 bg-primary/15 text-primary">
              <Captions className="h-4 w-4" />
            </div>
            <div className="flex flex-col">
              <span className="text-[13px] font-semibold tracking-tight text-foreground leading-none">
                Subtitle AI Studio
              </span>
              <span className="mt-0.5 text-[10px] font-mono text-muted-foreground">
                v1.0 · Studio
              </span>
            </div>
          </Link>

          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground lg:hidden"
            aria-label="Fermer le menu"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Navigation */}
        <nav className="space-y-6 px-3 py-4">
          <NavSection
            title="Production"
            items={PRIMARY_NAV}
            pathname={pathname}
            onNavigate={() => setMobileOpen(false)}
          />
          <NavSection
            title="Configuration"
            items={SYSTEM_NAV}
            pathname={pathname}
            onNavigate={() => setMobileOpen(false)}
          />
        </nav>
      </div>

      {/* Footer API health status */}
      <div className="border-t border-sidebar-border p-3">
        <div className="rounded-md border border-border/80 bg-card/70 px-3 py-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium text-muted-foreground">
              Backend FastAPI
            </span>
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium">
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  offline
                    ? "bg-rose-500"
                    : health?.database === "connected"
                      ? "bg-emerald-500"
                      : "bg-amber-400 animate-pulse"
                )}
              />
              <span
                className={cn(
                  offline
                    ? "text-rose-400"
                    : health?.database === "connected"
                      ? "text-emerald-400"
                      : "text-amber-300"
                )}
              >
                {offline
                  ? "Hors ligne"
                  : health?.database === "connected"
                    ? "Opérationnel"
                    : "Vérification…"}
              </span>
            </span>
          </div>
          <p className="mt-1 font-mono text-[10px] text-muted-foreground/80">
            {health
              ? `DB: ${health.database} · ${health.environment}`
              : "localhost:8000/api/v1"}
          </p>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-border bg-sidebar/95 px-4 backdrop-blur lg:hidden">
        <Link href="/" className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-md border border-primary/40 bg-primary/15 text-primary">
            <Captions className="h-4 w-4" />
          </div>
          <span className="text-sm font-semibold tracking-tight">
            Subtitle AI Studio
          </span>
        </Link>
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="rounded-md border border-border p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
          aria-label="Ouvrir le menu"
        >
          <Menu className="h-4 w-4" />
        </button>
      </header>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 w-64 border-r border-sidebar-border">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Desktop persistent sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:z-20 lg:block lg:w-60 lg:border-r lg:border-sidebar-border">
        {sidebarContent}
      </aside>
    </>
  );
}
