import type { Metadata } from "next";
import "./sturdy.css";

export const metadata: Metadata = {
  title: {
    default: "Sturdy — Automation built for production",
    template: "%s · Sturdy",
  },
  description:
    "Build dependable automations with isolated runs, clear history, and workflows your team can trust.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}