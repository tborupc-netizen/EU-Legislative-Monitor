import "./globals.css";
import type { Metadata } from "next";
import { cookies } from "next/headers";
export const metadata: Metadata = {
  title: "EU Legislative Monitor",
  description: "Overvågning af lovgivningsarbejdet i Rådet",
};
export default async function Layout({ children }: { children: React.ReactNode }) {
  const dark = (await cookies()).get("monitor-theme")?.value === "dark";
  return (
    <html lang="da" className={dark ? "dark" : undefined}>
      <body>{children}</body>
    </html>
  );
}
