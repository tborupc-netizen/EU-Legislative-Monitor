"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Landmark,
  LayoutGrid,
  Search,
  FolderPlus,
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
const menu = [
  ["/sager", "Mine sager", LayoutGrid],
  ["/tilfoej", "Tilføj sag", FolderPlus],
  ["/soeg", "Søg", Search],
  ["/indstillinger", "Indstillinger", Settings2],
] as const;
type Item = { id: string; name: string };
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
  function group(entries: (typeof menu)[number][]) {
    return (
      <SidebarMenu>
        {entries.map(([href, label, Icon]) => (
          <SidebarMenuItem key={href}>
            <SidebarMenuButton tooltip={label} asChild isActive={active(href)}>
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
        ))}
      </SidebarMenu>
    );
  }
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="border-b py-4">
        <Link href="/sager" className="flex items-center gap-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-white">
            <Landmark size={19} />
          </span>
          <span className="leading-4 group-data-[collapsible=icon]:hidden">
            <strong className="block tracking-tight">EU-monitor</strong>
            <span className="text-xs text-muted-foreground">Sager i Rådet</span>
          </span>
        </Link>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          {group(menu.slice(0, 1))}
          {items.length > 0 && (
            <SidebarMenu className="mt-1">
              {items.map((c) => (
                <SidebarMenuItem key={c.id}>
                  <SidebarMenuButton
                    tooltip={c.name}
                    asChild
                    isActive={decodeURIComponent(path) === "/sag/" + c.id}
                  >
                    <Link
                      href={caseUrl(c.id)}
                      onClick={() => setOpenMobile(false)}
                    >
                      {c.id === start ? <Pin /> : <Folder />}
                      <span>{c.name}</span>
                      <LinkPending className="group-data-[collapsible=icon]:hidden" />
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          )}
        </SidebarGroup>
        <SidebarGroup className="border-t">
          {group(menu.slice(1, 2))}
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="border-t">
        {group(menu.slice(2))}
        <div className="flex items-center gap-2 px-1 py-2">
          <UserRound className="size-7 rounded-full bg-sidebar-accent p-1.5" />
          <span className="truncate text-xs group-data-[collapsible=icon]:hidden">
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
        <header className="flex h-14 items-center gap-3 border-b px-4 md:px-7">
          <SidebarTrigger />
          <span className="h-4 border-l" />
          <span className="truncate text-sm font-medium">{name}</span>
        </header>
        <main
          id="indhold"
          className="mx-auto w-full max-w-[1600px] space-y-6 px-4 py-6 md:px-8 md:py-8"
        >
          {children}
        </main>
      </SidebarInset>
    </SidebarProvider>
  );
}
