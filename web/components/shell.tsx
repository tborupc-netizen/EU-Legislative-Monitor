"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Landmark,
  Moon,
  Sun,
  LayoutGrid,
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
  ["/indstillinger", "Indstillinger", Settings2],
] as const;
type Item = { id: string; name: string };
const itemClass =
  "h-8 gap-2 rounded-md px-2 text-sm text-sidebar-foreground hover:bg-sidebar-accent data-[active=true]:bg-sidebar-accent data-[active=true]:text-sidebar-accent-foreground";

function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  document.cookie = `monitor-theme=${dark ? "dark" : "light"}; Path=/; Max-Age=31536000; SameSite=Lax`;
}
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
      <SidebarHeader className="min-h-16 flex-row items-center gap-2 px-4 group-data-[collapsible=icon]:flex-col group-data-[collapsible=icon]:px-2">
        <Link href="/sager" aria-label="EU-monitor – mine sager" className="flex min-w-0 flex-1 items-center gap-2">
          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-brand-mark text-white">
            <Landmark size={18} aria-hidden="true" />
          </span>
          <strong className="text-sm font-semibold text-foreground group-data-[collapsible=icon]:hidden">EU-monitor</strong>
        </Link>
        <SidebarTrigger
          className="shrink-0 text-muted-foreground"
          title="Skift sidepanel"
        />
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup className="gap-1 px-2 py-2">
          <SidebarMenu>
            {entry(menu[0])}
          </SidebarMenu>
          <SidebarGroupLabel className="mt-3">
            Fulgte sager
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
                    aria-current={decodeURIComponent(path) === "/sag/" + c.id ? "page" : undefined}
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
          <SidebarMenuItem>
            <SidebarMenuButton onClick={toggleTheme} className={itemClass} tooltip="Skift tema" aria-label="Skift tema">
              <Moon className="dark:hidden" />
              <Sun className="hidden dark:block" />
              <span className="dark:hidden">Mørkt tema</span>
              <span className="hidden dark:block">Lyst tema</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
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
  const isOverview = path === "/" || path === "/sager";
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
        <header className="flex min-h-16 items-center gap-3 border-b px-4 md:px-8">
          {/* On phones the sidebar is a drawer, so it needs an opener outside it. */}
          <SidebarTrigger className="md:hidden" />
          <span className="h-4 border-l" aria-hidden="true" />
          <span className="truncate text-sm font-medium">{name}</span>
          {/* A page puts its own status here, e.g. the case's last update (components/topbar.tsx). */}
          <div
            id={TOPBAR_END}
            className="ms-auto shrink-0 text-xs whitespace-nowrap text-muted-foreground"
          />
        </header>
        <main
          id="indhold"
          className={
            "mx-auto w-full " +
            (isOverview
              ? "max-w-[1600px] space-y-7 px-4 py-6 md:px-12 md:py-10"
              : "px-4 py-6 sm:px-6 lg:px-8 lg:py-8 " +
                (id ? "max-w-7xl" : "max-w-[52rem] space-y-6"))
          }
        >
          {children}
        </main>
      </SidebarInset>
    </SidebarProvider>
  );
}
