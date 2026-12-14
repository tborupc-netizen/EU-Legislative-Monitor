"use client";

import { Check, ChevronsUpDown } from "lucide-react";

import { BrandTile } from "@/components/brand-mark";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger
} from "@/components/ui/dropdown-menu";
import { CURRENT_APP, getApps, type AppKey } from "@/lib/apps";
import { cn } from "@/lib/utils";

/**
 * Skifter mellem søsterapplikationerne HvemSigerEU, NextEU og TrackEU.
 *
 * Genbrugelig: komponenten kender kun `lib/apps.ts` og den aktive app.
 * Valg navigerer i samme fane (almindeligt link). Virker i udfoldet og
 * sammenfoldet sidebjælke, i mobilnavigationen og med tastaturet (Radix).
 */
export function AppSwitcher({ collapsed = false, current = CURRENT_APP }: { collapsed?: boolean; current?: AppKey }) {
  const apps = getApps();
  const active = apps.find((app) => app.key === current) ?? apps[0];

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className={cn(
          "flex min-w-0 flex-1 items-center gap-2 rounded-md p-2 text-left outline-none transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring data-[state=open]:bg-sidebar-accent",
          collapsed && "flex-none justify-center p-1.5"
        )}
        aria-label={`${active.name} – skift applikation`}
        title={collapsed ? `${active.name} – skift applikation` : undefined}
      >
        <BrandTile app={active.key} />
        {collapsed ? null : (
          <>
            <span className="grid min-w-0 flex-1 leading-tight">
              <span className="truncate text-sm font-semibold text-sidebar-accent-foreground">{active.name}</span>
            </span>
            <ChevronsUpDown className="size-4 shrink-0 text-sidebar-foreground/60" aria-hidden="true" />
          </>
        )}
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        side={collapsed ? "right" : "bottom"}
        sideOffset={collapsed ? 8 : 4}
        className="w-64"
      >
        <DropdownMenuLabel>Applikationer</DropdownMenuLabel>
        {apps.map((app) => {
          const isActive = app.key === active.key;
          return (
            <DropdownMenuItem key={app.key} asChild className="gap-2 p-2">
              <a href={app.url} aria-current={isActive ? "page" : undefined}>
                <BrandTile app={app.key} className="size-7" />
                <span className="grid min-w-0 flex-1 leading-tight">
                  <span className="truncate font-medium">{app.name}</span>
                  <span className="truncate text-xs text-muted-foreground">{app.description}</span>
                </span>
                {isActive ? <Check className="ml-auto text-foreground" aria-label="Aktiv" /> : null}
              </a>
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
