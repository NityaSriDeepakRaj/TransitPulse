import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "TransitPulse Driver — BMTC Trip Console",
  description:
    "Mobile-first BMTC driver console showing assigned route, upcoming stops, crowd levels, boarding counts, and dispatch acknowledgements.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  themeColor: "#F6F7F9",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen bg-bg font-sans text-text antialiased selection:bg-accent-soft selection:text-accent">
        {children}
      </body>
    </html>
  );
}
