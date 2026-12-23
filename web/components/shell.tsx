"use client";
import { NavLink } from "@/components/nav-link";
import { usePathname } from "next/navigation";
import {
  Moon,
  Sun,
  LayoutGrid,
  LogIn,
  Plus,
  Settings,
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
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";
import { caseName, caseUrl } from "@/lib/format";
import { AppSwitcher } from "@/components/app-switcher";
import { LinkPending } from "@/components/link-pending";
import { TOPBAR_END } from "@/components/topbar";
const menu = [
  ["/sager", "Mine sager", LayoutGrid],
  ["/tilfoej", "Tilføj sag", Plus],
  ["/indstillinger", "Indstillinger", Settings],
] as const;
const login = ["/login", "Log ind", LogIn] as const;
type Account = { items: { id: string; name: string }[]; email: string; start?: string };
const hoverClass =
  "rounded-md outline-none transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring";
const itemClass =
  hoverClass + " h-8 gap-2 px-2 text-sm text-sidebar-foreground group-data-[collapsible=icon]:w-full! group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:[&>span]:sr-only";

function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  document.cookie = `monitor-theme=${dark ? "dark" : "light"}; Path=/; Max-Age=31536000; SameSite=Lax`;
}
function Navigation({ account }: { account?: Account }) {
  const path = usePathname(),
    { isMobile, state, setOpenMobile } = useSidebar();
  const active = (href: string) =>
    path === href || (href === "/sager" && path === "/");
  function entry([href, label, Icon]: (typeof menu)[number] | typeof login) {
    return (
      <SidebarMenuItem key={href}>
        <SidebarMenuButton
          tooltip={label}
          asChild
          isActive={active(href)}
          className={itemClass}
        >
          <NavLink
            href={href}
            aria-current={active(href) ? "page" : undefined}
            onClick={() => setOpenMobile(false)}
          >
            <Icon />
            <span>{label}</span>
            <LinkPending className="group-data-[collapsible=icon]:hidden" />
          </NavLink>
        </SidebarMenuButton>
      </SidebarMenuItem>
    );
  }
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="min-h-16 flex-row items-center gap-1 p-2 group-data-[collapsible=icon]:justify-center">
        <AppSwitcher collapsed={!isMobile && state === "collapsed"} />
        <SidebarTrigger
          className="shrink-0 text-sidebar-foreground/70 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground group-data-[collapsible=icon]:hidden"
        />
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup className="gap-1 px-2 py-2">
          {account ? (
            <>
              <SidebarMenu>
                {entry(menu[0])}
              </SidebarMenu>
              <SidebarGroupLabel className="mt-3">
                Fulgte sager
              </SidebarGroupLabel>
              <SidebarMenu className="gap-1">
                {account.items.map((c) => (
                  <SidebarMenuItem key={c.id}>
                    <SidebarMenuButton
                      tooltip={c.name}
                      asChild
                      isActive={decodeURIComponent(path) === "/sag/" + c.id}
                      className={itemClass}
                    >
                      <NavLink
                        href={caseUrl(c.id)}
                        aria-current={decodeURIComponent(path) === "/sag/" + c.id ? "page" : undefined}
                        onClick={() => setOpenMobile(false)}
                      >
                        {c.id === account.start ? <Pin /> : <Folder />}
                        <span className="truncate">{c.name}</span>
                        <LinkPending className="group-data-[collapsible=icon]:hidden" />
                      </NavLink>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
                {entry(menu[1])}
              </SidebarMenu>
            </>
          ) : (
            <SidebarMenu>{entry(login)}</SidebarMenu>
          )}
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="gap-1 border-t border-sidebar-border p-2">
        <SidebarMenu className="gap-1">
          {account && entry(menu[2])}
          <SidebarMenuItem>
            <SidebarMenuButton onClick={toggleTheme} className={itemClass} tooltip="Skift tema" aria-label="Skift tema">
              <Moon className="dark:hidden" />
              <Sun className="hidden dark:block" />
              <span className="dark:hidden">Mørkt tema</span>
              <span className="hidden dark:block">Lyst tema</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        {account && (
          <NavLink
            href="/konto"
            aria-label="Min konto"
            title="Min konto"
            aria-current={active("/konto") ? "page" : undefined}
            onClick={() => setOpenMobile(false)}
            className={hoverClass + " flex items-center gap-2 px-2.5 py-[7px] text-[13px] text-muted-foreground group-data-[collapsible=icon]:px-2"}
          >
            <UserRound className="size-4 shrink-0" aria-hidden="true" />
            <span className="truncate group-data-[collapsible=icon]:hidden">
              {account.email}
            </span>
          </NavLink>
        )}
      </SidebarFooter>
    </Sidebar>
  );
}
function PageHeader({ name, isOverview }: { name: string; isOverview: boolean }) {
  const { state } = useSidebar();
  return (
    <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center gap-2 border-b bg-background px-4 sm:px-6 lg:px-8">
      <SidebarTrigger
        className={"-ml-1 shrink-0 text-muted-foreground " + (state === "expanded" ? "md:hidden" : "")}
      />
      <span className="mr-2 h-4 shrink-0 border-l" aria-hidden="true" />
      <Breadcrumb aria-label="Brødkrummesti" className="min-w-0">
        <BreadcrumbList className="flex-nowrap">
          {isOverview ? (
            <BreadcrumbItem><BreadcrumbPage>TrackEU</BreadcrumbPage></BreadcrumbItem>
          ) : (
            <>
              <BreadcrumbItem className="hidden shrink-0 sm:block">
                <BreadcrumbLink asChild><NavLink href="/sager">TrackEU</NavLink></BreadcrumbLink>
              </BreadcrumbItem>
              <BreadcrumbSeparator className="hidden sm:block" />
              <BreadcrumbItem className="min-w-0">
                <BreadcrumbPage className="truncate" title={name}>{name}</BreadcrumbPage>
              </BreadcrumbItem>
            </>
          )}
        </BreadcrumbList>
      </Breadcrumb>
      <div id={TOPBAR_END} className="ms-auto shrink-0 text-xs whitespace-nowrap text-muted-foreground" />
    </header>
  );
}

export function Shell({ account, children }: { account?: Account; children: React.ReactNode }) {
  const path = usePathname();
  const id = path.startsWith("/sag/") ? decodeURIComponent(path.slice(5)) : "";
  const isOverview = path === "/" || path === "/sager";
  const name = id
    ? (account?.items.find((c) => c.id === id)?.name ?? caseName(id))
    : (path === "/konto" ? "Min konto" : menu.find(([h]) => h === path)?.[1] ?? "Mine sager");
  return (
    <SidebarProvider>
      <Navigation account={account} />
      <SidebarInset className="min-w-0">
        <a href="#indhold" className="sr-only focus:not-sr-only">
          Gå til indhold
        </a>
        <PageHeader name={name} isOverview={isOverview} />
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
