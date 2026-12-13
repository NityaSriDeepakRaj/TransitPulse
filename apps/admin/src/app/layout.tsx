import type { Metadata } from "next";
import "leaflet/dist/leaflet.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "TransitPulse Admin — BMTC Fleet & Crowd Operations",
  description:
    "Demand-responsive, fairness-aware fleet rebalancing and crowd intelligence dashboard for BMTC Bengaluru.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-bg font-sans text-text antialiased selection:bg-accent-soft selection:text-accent">
        {children}
      </body>
    </html>
  );
}
