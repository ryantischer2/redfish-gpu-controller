import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Redfish Controller",
  description: "Multi-tenant Redfish endpoint controller"
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

