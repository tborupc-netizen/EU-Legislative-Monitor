"use client";
import { Fragment, useMemo, useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  ChevronRight,
  ChevronLeft,
  Search,
  TriangleAlert,
} from "lucide-react";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
  TooltipProvider,
} from "@/components/ui/tooltip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  accessLabels,
  seriesLabels,
  docDate,
  describeTitle,
} from "@/lib/document-labels";
import type { DocumentGroup } from "@/lib/documents";
import { DocumentSheet } from "./document-sheet";

export function AccessMark({ value }: { value: string }) {
  const tone: Record<string, string> = {
    public: "bg-emerald-600",
    partial: "bg-amber-500",
    not_public: "bg-slate-700",
    unknown: "bg-slate-300",
  };
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs">
      <span
        aria-hidden="true"
        className={"size-1.5 rounded-full " + (tone[value] ?? tone.unknown)}
      />
      {accessLabels[value] ?? "Uafklaret"}
    </span>
  );
}

function Series({ code }: { code: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          className="rounded border px-1.5 py-0.5 font-mono text-xs text-muted-foreground"
        >
          {code}
        </button>
      </TooltipTrigger>
      <TooltipContent>
        {seriesLabels[code] ?? "Officiel dokumentserie " + code}
      </TooltipContent>
    </Tooltip>
  );
}

export function DocumentTable({
  groups,
  unlinked,
  initialDocument,
}: {
  groups: DocumentGroup[];
  unlinked: boolean;
  initialDocument?: string;
}) {
  const [query, setQuery] = useState(""),
    [access, setAccess] = useState(""),
    [series, setSeries] = useState(""),
    [language, setLanguage] = useState(""),
    [from, setFrom] = useState(""),
    [to, setTo] = useState(""),
    [onlyLoose, setOnlyLoose] = useState(unlinked);
  const types = useMemo(
    () =>
      [...new Set(groups.flatMap((g) => g.versions.map((v) => v.type)))]
        .filter(Boolean)
        .sort(),
    [groups],
  );
  const [expanded, setExpanded] = useState<string[]>([]),
    [selected, setSelected] = useState<string | null>(
      groups.some((g) => g.id === initialDocument) ? initialDocument! : null,
    );
  const [sorting, setSorting] = useState<SortingState>([
    { id: "date", desc: true },
  ]);
  const [pagination, setPagination] = useState({ pageIndex: 0, pageSize: 15 });
  const data = useMemo(
    () =>
      groups.flatMap((group) => {
        const versions = onlyLoose
          ? group.versions.filter((v) => !v.meetings.length)
          : group.versions;
        if (!versions.length) return [];
        const needle = query.trim().toLocaleLowerCase("da");
        const [kind, code] = language.split(":");
        if (
          !versions.some(
            (v) =>
              (!access || v.access === access) &&
              (!series || v.type === series) &&
              (!from || (v.date && v.date >= from)) &&
              (!to || (v.date && v.date <= to)) &&
              (!language ||
                (kind === "pdf"
                  ? v.releases.some((r) => r.language === code)
                  : v.languages.includes(code))) &&
              [v.id, v.title, v.category, v.subject]
                .join(" ")
                .toLocaleLowerCase("da")
                .includes(needle),
          )
        )
          return [];
        return [{ id: group.id, versions }];
      }),
    [groups, query, access, series, language, from, to, onlyLoose],
  );
  const cols = useMemo<ColumnDef<DocumentGroup>[]>(
    () => [
      {
        id: "id",
        accessorKey: "id",
        header: "Dokumentnummer",
        cell: ({ row }) => (
          <button
            className="font-mono font-semibold text-primary hover:underline"
            onClick={() => setSelected(row.original.id)}
          >
            {row.original.id}
          </button>
        ),
      },
      {
        id: "title",
        accessorFn: (g) => g.versions.find((v) => v.title)?.title ?? "",
        header: "Titel",
        cell: ({ row, getValue }) => {
          const described = describeTitle(
            String(getValue()),
            row.original.versions.find((v) => v.subject)?.subject ?? null,
          );
          return (
            <span className="block min-w-44 max-w-96 whitespace-normal">
              <span
                title={described.title}
                className="line-clamp-2 text-sm leading-5"
              >
                {described.title}
              </span>
              {described.subject && (
                <span
                  className="block text-xs text-muted-foreground"
                  data-testid="subject-label"
                >
                  Emne ifølge kildens dokumentlink: {described.subject}
                </span>
              )}
            </span>
          );
        },
      },
      {
        id: "type",
        accessorFn: (g) => g.versions[0].type,
        header: "Type",
        cell: ({ getValue }) => <Series code={String(getValue())} />,
      },
      {
        id: "date",
        accessorFn: (g) => g.versions[0].date,
        header: "Seneste dato",
        cell: ({ getValue }) => docDate(String(getValue())),
      },
      {
        id: "access",
        accessorFn: (g) =>
          [...new Set(g.versions.map((v) => v.access))].sort().join(" "),
        header: "Adgang",
        cell: ({ getValue }) => (
          <span className="grid gap-1">
            {String(getValue())
              .split(" ")
              .map((s) => (
                <AccessMark key={s} value={s} />
              ))}
          </span>
        ),
      },
      {
        id: "pdf",
        accessorFn: (g) =>
          [
            ...new Set(
              g.versions.flatMap((v) => v.releases.map((r) => r.language)),
            ),
          ]
            .sort()
            .join(" · ")
            .toUpperCase(),
        header: "PDF",
        cell: ({ getValue }) => (
          <span title="Offentliggjorte PDF-udgaver med verificeret link">
            {String(getValue()) || "—"}
          </span>
        ),
      },
      {
        id: "languages",
        accessorFn: (g) =>
          [...new Set(g.versions.flatMap((v) => v.languages))]
            .sort()
            .join(", "),
        header: "Sprog i metadata",
        cell: ({ getValue }) => {
          const codes = String(getValue())
            .toUpperCase()
            .split(", ")
            .filter(Boolean);
          const primary = codes.filter((c) => ["DA", "EN"].includes(c));
          const display = primary.length ? primary : codes.slice(0, 2);
          return (
            <span title={"Sprog i kildens metadata: " + codes.join(", ")}>
              {display.join(" · ") || "—"}
              {codes.length > display.length
                ? " +" + (codes.length - display.length)
                : ""}
            </span>
          );
        },
      },
      {
        id: "versions",
        accessorFn: (g) => g.versions.length,
        header: "Versioner",
      },
      {
        id: "meetings",
        accessorFn: (g) => new Set(g.versions.flatMap((v) => v.meetings)).size,
        header: "Møder",
        cell: ({ getValue }) => (getValue() ? String(getValue()) : "—"),
      },
    ],
    [],
  );
  // This shadcn data table consumes TanStack v8's stateful instance directly.
  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({
    data,
    columns: cols,
    getRowId: (g) => g.id,
    state: { sorting, pagination },
    onSortingChange: setSorting,
    onPaginationChange: setPagination,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
  });
  function first() {
    setPagination((p) => ({ ...p, pageIndex: 0 }));
  }
  return (
    <TooltipProvider>
      <section aria-label="Dokumentoversigt" className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-48 max-w-sm grow">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
            <Input
              aria-label="Søg i dokumenter"
              placeholder="Søg i dokumenter…"
              className="pl-9"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                first();
              }}
            />
          </div>
          <select
            className="h-9 rounded-md border bg-background px-2 text-sm"
            aria-label="Adgangsstatus"
            value={access}
            onChange={(e) => {
              setAccess(e.target.value);
              first();
            }}
          >
            <option value="">Alle adgangsstatusser</option>
            {Object.entries(accessLabels).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select
            className="h-9 rounded-md border bg-background px-2 text-sm"
            aria-label="Dokumenttype"
            value={series}
            onChange={(e) => {
              setSeries(e.target.value);
              first();
            }}
          >
            <option value="">Alle dokumenttyper</option>
            {types.map((t) => (
              <option key={t} value={t}>
                {t} · {seriesLabels[t] ?? "Officiel dokumentserie"}
              </option>
            ))}
          </select>
          <select
            className="h-9 rounded-md border bg-background px-2 text-sm"
            aria-label="Sprog"
            value={language}
            onChange={(e) => {
              setLanguage(e.target.value);
              first();
            }}
          >
            <option value="">Alle sprog</option>
            <option value="pdf:da">Offentliggjort PDF på dansk</option>
            <option value="pdf:en">Offentliggjort PDF på engelsk</option>
            <option value="meta:da">Dansk i metadata</option>
            <option value="meta:en">Engelsk i metadata</option>
          </select>
          <label className="flex items-center gap-1.5 text-sm">
            Fra
            <Input
              type="date"
              className="h-9 w-auto"
              aria-label="Dokumentdato fra"
              value={from}
              onChange={(e) => {
                setFrom(e.target.value);
                first();
              }}
            />
          </label>
          <label className="flex items-center gap-1.5 text-sm">
            Til
            <Input
              type="date"
              className="h-9 w-auto"
              aria-label="Dokumentdato til"
              value={to}
              onChange={(e) => {
                setTo(e.target.value);
                first();
              }}
            />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={onlyLoose}
              onChange={(e) => {
                setOnlyLoose(e.target.checked);
                first();
              }}
            />
            Kun uden mødetilknytning
          </label>
        </div>
        <div className="overflow-hidden rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/60">
                <TableHead className="w-7">
                  <span className="sr-only">Udfold</span>
                </TableHead>
                {table.getHeaderGroups()[0].headers.map((header) => {
                  const order = header.column.getIsSorted(),
                    Icon =
                      order === "asc"
                        ? ArrowUp
                        : order === "desc"
                          ? ArrowDown
                          : ArrowUpDown;
                  return (
                    <TableHead
                      key={header.id}
                      aria-sort={
                        order === "asc"
                          ? "ascending"
                          : order === "desc"
                            ? "descending"
                            : "none"
                      }
                    >
                      <button
                        className="inline-flex items-center gap-1 text-xs font-semibold"
                        onClick={header.column.getToggleSortingHandler()}
                      >
                        {flexRender(
                          header.column.columnDef.header,
                          header.getContext(),
                        )}
                        <Icon className="size-3 opacity-60" />
                      </button>
                    </TableHead>
                  );
                })}
              </TableRow>
            </TableHeader>
            <TableBody>
              {table.getRowModel().rows.map((row) => {
                const open = expanded.includes(row.id),
                  Chevron = open ? ChevronDown : ChevronRight;
                return (
                  <Fragment key={row.id}>
                    <TableRow>
                      <TableCell className="px-1">
                        <Button
                          variant="ghost"
                          size="icon-xs"
                          aria-expanded={open}
                          aria-label={
                            (open ? "Skjul" : "Vis") +
                            " versioner for " +
                            row.id
                          }
                          onClick={() =>
                            setExpanded((prev) =>
                              open
                                ? prev.filter((id) => id !== row.id)
                                : [...prev, row.id],
                            )
                          }
                        >
                          <Chevron />
                        </Button>
                      </TableCell>
                      {row.getVisibleCells().map((cell) => (
                        <TableCell key={cell.id} className="py-2.5 text-xs">
                          {flexRender(
                            cell.column.columnDef.cell,
                            cell.getContext(),
                          )}
                        </TableCell>
                      ))}
                    </TableRow>
                    {open &&
                      row.original.versions.map((v) => (
                        <TableRow key={v.id} className="bg-muted/35">
                          <TableCell />
                          <TableCell colSpan={2}>
                            <button
                              className="whitespace-normal text-left font-mono text-xs hover:underline"
                              onClick={() => setSelected(row.id)}
                            >
                              {v.id}
                            </button>
                            {v.releases.length > 0 && (
                              <div className="mt-1 flex flex-wrap gap-x-2 text-xs">
                                {v.releases.map((f) => (
                                  <a
                                    key={f.url}
                                    href={f.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-primary underline"
                                    aria-label={[
                                      v.id,
                                      f.language.toUpperCase(),
                                      f.component,
                                      f.kind === "partial"
                                        ? "Offentlig del"
                                        : "PDF",
                                    ]
                                      .filter(Boolean)
                                      .join(" · ")}
                                  >
                                    {f.language.toUpperCase()}{" "}
                                    {f.kind === "partial"
                                      ? "delvis PDF"
                                      : "PDF"}
                                    {v.releases.filter(
                                      (r) => r.language === f.language,
                                    ).length > 1
                                      ? " · " + f.component
                                      : ""}
                                  </a>
                                ))}
                              </div>
                            )}
                          </TableCell>
                          <TableCell>
                            <Series code={v.type} />
                          </TableCell>
                          <TableCell className="text-xs">
                            {docDate(v.date)}
                          </TableCell>
                          <TableCell>
                            <AccessMark value={v.access} />
                          </TableCell>
                          <TableCell className="text-xs">
                            {[...new Set(v.releases.map((r) => r.language))]
                              .join(" · ")
                              .toUpperCase() || "—"}
                          </TableCell>
                          <TableCell className="max-w-40 whitespace-normal text-xs">
                            {v.languages.join(" · ").toUpperCase() || "—"}
                          </TableCell>
                          <TableCell>
                            {v.indexIssue && (
                              <span className="flex items-center gap-1 text-xs">
                                <TriangleAlert className="size-3.5" />
                                Indeksering
                              </span>
                            )}
                          </TableCell>
                          <TableCell>{v.meetings.length || "—"}</TableCell>
                        </TableRow>
                      ))}
                  </Fragment>
                );
              })}
              {!data.length && (
                <TableRow>
                  <TableCell
                    colSpan={10}
                    className="h-24 text-center text-muted-foreground"
                  >
                    Ingen dokumenter matcher denne visning.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>{data.length} grunddokumenter</span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="icon-sm"
              aria-label="Forrige side"
              disabled={!table.getCanPreviousPage()}
              onClick={() => table.previousPage()}
            >
              <ChevronLeft />
            </Button>
            <span>
              Side {table.getPageCount() ? pagination.pageIndex + 1 : 0} af{" "}
              {table.getPageCount()}
            </span>
            <Button
              variant="outline"
              size="icon-sm"
              aria-label="Næste side"
              disabled={!table.getCanNextPage()}
              onClick={() => table.nextPage()}
            >
              <ChevronRight />
            </Button>
          </div>
        </div>
        {selected && (
          <DocumentSheet
            key={selected}
            id={selected}
            onClose={() => setSelected(null)}
          />
        )}
      </section>
    </TooltipProvider>
  );
}
