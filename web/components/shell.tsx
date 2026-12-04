"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Landmark,
  LayoutGrid,
  Search,
  Plus,
  Settings2,
  Folder,
  Pin,
  UserRound,
} from "lucide-react";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarInset,
  SidebarTrigger,
  useSidebar,
} from "@/components/ui/sidebar";
import { caseName, caseUrl } from "@/lib/format";
import { LinkPending } from "@/components/link-pending";
import { TOPBAR_END } from "@/components/topbar";
const menu = [
  ["/sager", "Mine sager", LayoutGrid],
  ["/tilfoej", "Tilføj sag", Plus],
  ["/soeg", "Søg", Search],
  ["/indstillinger", "Indstillinger", Settings2],
] as const;
type Item = { id: string; name: string };
/** Sidebar items: compact rows; the active item has the brand tint, never a strong frame. */
const itemClass =
  "h-auto px-2.5 py-[7px] text-sm text-sidebar-foreground hover:bg-line-soft hover:text-foreground data-[active=true]:bg-brand-tint data-[active=true]:font-medium data-[active=true]:text-foreground";
function Navigation({
  items,
  email,
  start,
}: {
  items: Item[];
  email: string;
  start?: string;
}) {
  const path = usePathname(),
    { setOpenMobile } = useSidebar();
  const active = (href: string) =>
    path === href || (href === "/sager" && path === "/");
  function entry([href, label, Icon]: (typeof menu)[number], extra = "") {
    return (
      <SidebarMenuItem key={href}>
        <SidebarMenuButton
          tooltip={label}
          asChild
          isActive={active(href)}
          className={itemClass + " " + extra}
        >
          <Link
            href={href}
            aria-current={active(href) ? "page" : undefined}
            onClick={() => setOpenMobile(false)}
          >
            <Icon />
            <span>{label}</span>
            <LinkPending className="group-data-[collapsible=icon]:hidden" />
          </Link>
        </SidebarMenuButton>
      </SidebarMenuItem>
    );
  }
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="flex-row items-center gap-2 border-b px-4 py-[18px] group-data-[collapsible=icon]:flex-col group-data-[collapsible=icon]:px-2">
        <Link href="/sager" className="flex min-w-0 flex-1 items-center gap-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-brand text-white">
            <Landmark size={18} aria-hidden="true" />
          </span>
          <span className="flex flex-col leading-tight group-data-[collapsible=icon]:hidden">
            <strong className="text-sm font-semibold">EU-monitor</strong>
            <span className="text-xs text-muted-foreground">Sager i Rådet</span>
          </span>
        </Link>
        <SidebarTrigger
          className="shrink-0 text-muted-foreground"
          title="Skift sidepanel"
        />
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup className="px-2.5 py-3 group-data-[collapsible=icon]:px-2">
          <SidebarMenu className="gap-0.5">
            {entry(menu[0], "py-2")}
          </SidebarMenu>
          <SidebarGroupLabel className="h-auto px-2.5 pt-3.5 pb-1 font-mono text-[11px] font-normal text-faint">
            FULGTE SAGER
          </SidebarGroupLabel>
          <SidebarMenu className="gap-0.5">
            {items.map((c) => (
              <SidebarMenuItem key={c.id}>
                <SidebarMenuButton
                  tooltip={c.name}
                  asChild
                  isActive={decodeURIComponent(path) === "/sag/" + c.id}
                  className={itemClass}
                >
                  <Link
                    href={caseUrl(c.id)}
                    onClick={() => setOpenMobile(false)}
                  >
                    {c.id === start ? <Pin /> : <Folder />}
                    <span className="truncate">{c.name}</span>
                    <LinkPending className="group-data-[collapsible=icon]:hidden" />
                  </Link>
                </SidebarMenuButton>
              </SidebarMenuItem>
            ))}
            {entry(menu[1], "text-muted-foreground")}
          </SidebarMenu>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="gap-0.5 border-t px-2.5 pt-3 pb-4 group-data-[collapsible=icon]:px-2">
        <SidebarMenu className="gap-0.5">
          {menu.slice(2).map((m) => entry(m))}
        </SidebarMenu>
        <div className="flex items-center gap-2 px-2.5 py-[7px] text-[13px] text-muted-foreground group-data-[collapsible=icon]:px-2">
          <UserRound className="size-4 shrink-0" aria-hidden="true" />
          <span className="truncate group-data-[collapsible=icon]:hidden">
            {email}
          </span>
        </div>
      </SidebarFooter>
    </Sidebar>
  );
}
export function Shell({
  items,
  email,
  start,
  children,
}: {
  items: Item[];
  email: string;
  start?: string;
  children: React.ReactNode;
}) {
  const path = usePathname();
  const id = path.startsWith("/sag/") ? decodeURIComponent(path.slice(5)) : "";
  const name = id
    ? (items.find((c) => c.id === id)?.name ?? caseName(id))
    : (menu.find(([h]) => h === path)?.[1] ?? "Mine sager");
  return (
    <SidebarProvider>
      <Navigation items={items} email={email} start={start} />
      <SidebarInset className="min-w-0">
        <a href="#indhold" className="sr-only focus:not-sr-only">
          Gå til indhold
        </a>
        <header className="flex h-12 items-center gap-3 border-b px-4 md:px-6">
          {/* On phones the sidebar is a drawer, so it needs an opener outside it. */}
          <SidebarTrigger className="md:hidden" />
          <span className="h-4 border-l md:hidden" />
          <span className="truncate text-sm font-medium">{name}</span>
          {/* A page puts its own status here, e.g. the case's last update (components/topbar.tsx). */}
          <div
            id={TOPBAR_END}
            className="ms-auto shrink-0 text-xs whitespace-nowrap text-muted-foreground"
          />
        </header>
        {/* The case page lays out its own full-width header and body; other pages get the padding. */}
        <main
          id="indhold"
          className={
            "mx-auto w-full max-w-[1600px] " +
            (id ? "" : "space-y-7 px-4 py-6 md:px-12 md:py-10")
          }
        >
          {children}
        </main>
      </SidebarInset>
    </SidebarProvider>
  );
}
