"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Landmark,
  LayoutDashboard,
  CalendarDays,
  Search,
  History,
  Folders,
  FolderPlus,
  Settings2,
  ChevronRight,
  BookOpen,
  Folder,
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
const menu = [
  ["/", "Overblik", LayoutDashboard],
  ["/moeder", "Alle møder", CalendarDays],
  ["/soeg", "Søgning", Search],
  ["/aendringer", "Seneste ændringer", History],
  ["/sager", "Mine lovgivningssager", Folders],
  ["/tilfoej", "Tilføj lovgivningssag", FolderPlus],
  ["/indstillinger", "Indstillinger", Settings2],
] as const;
type Item = { id: string; name: string };
function Navigation({ items, email }: { items: Item[]; email: string }) {
  const path = usePathname(),
    { setOpenMobile } = useSidebar();
  const active = (href: string) => path === href;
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
        <Link href="/" className="flex items-center gap-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-white">
            <Landmark size={19} />
          </span>
          <strong className="leading-4 tracking-tight group-data-[collapsible=icon]:hidden">
            EU Legislative
            <br />
            Monitor
          </strong>
        </Link>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>{group(menu.slice(0, 4))}</SidebarGroup>
        <SidebarGroup className="border-t">
          <SidebarGroupLabel>Sagsbibliotek</SidebarGroupLabel>
          {group(menu.slice(4, 6))}
          {items.length > 0 && (
            <SidebarMenu className="mt-3">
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
                      <Folder />
                      <span>{c.name}</span>
                      <LinkPending className="group-data-[collapsible=icon]:hidden" />
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          )}
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="border-t">
        {group(menu.slice(6))}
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
  children,
}: {
  items: Item[];
  email: string;
  children: React.ReactNode;
}) {
  const path = usePathname();
  const name = path.startsWith("/sag/")
    ? caseName(decodeURIComponent(path.slice(5)))
    : menu.find(([h]) => h === path)?.[1];
  return (
    <SidebarProvider>
      <Navigation items={items} email={email} />
      <SidebarInset className="min-w-0">
        <a href="#indhold" className="sr-only focus:not-sr-only">
          Gå til indhold
        </a>
        <header className="flex h-14 items-center gap-3 border-b px-4 md:px-7">
          <SidebarTrigger />
          <span className="h-4 border-l" />
          <nav
            aria-label="Brødkrumme"
            className="flex min-w-0 items-center gap-2 text-xs"
          >
            <BookOpen size={14} />
            <Link href="/" className="subtle">
              Arbejdsområde
            </Link>
            <ChevronRight size={12} />
            <span className="truncate font-medium">{name}</span>
          </nav>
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
