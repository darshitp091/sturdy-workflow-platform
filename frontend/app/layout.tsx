import type { Metadata } from "next";
import "./sturdy.css";
import "./visual-refresh.css";
import "./home-experience.css";
import "./platform-refresh.css";
import "./workspace-refresh.css";
import "./policy.css";
import "./legal.css";

export const metadata: Metadata = {
  title: {
    default: "Sturdy — Workflow automation made clear",
    template: "%s · Sturdy",
  },
  description:
    "Build workflows your team can follow, inspect every run, and keep changes traceable.",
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