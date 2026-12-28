import type { Metadata } from "next";
import { Google_Sans_Flex, Google_Sans_Code } from "next/font/google";
import "./globals.css";
const sans = Google_Sans_Flex({
  subsets: ["latin"],
  variable: "--font-sans",
  weight: "variable",
  axes: ["opsz"],
  display: "swap",
  adjustFontFallback: false,
  fallback: ["Arial", "sans-serif"],
});
const mono = Google_Sans_Code({
  subsets: ["latin"],
  variable: "--font-mono",
  weight: ["400", "500"],
  display: "swap",
  adjustFontFallback: false,
  fallback: ["Courier New", "monospace"],
});
export const metadata: Metadata = {
  title: "Chimera — Space Biology Research",
  description:
    "An evidence-backed research workspace for space biology literature, NASA experiment metadata, and scientific synthesis.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className={`${sans.variable} ${mono.variable}`}>
        {children}
      </body>
    </html>
  );
}
