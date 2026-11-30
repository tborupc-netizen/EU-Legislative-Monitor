import "./globals.css";
import type { Metadata } from "next";
export const metadata: Metadata = {
  title: "EU Legislative Monitor",
  description: "Overvågning af lovgivningsarbejdet i Rådet",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="da">
      <body>{children}</body>
    </html>
  );
}
