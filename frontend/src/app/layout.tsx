import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(/\/$/, "");
const title = "VoxAI — Every Conversation. Intelligently Understood.";
const description =
  "VoxAI turns spoken conversations into structured, searchable and actionable knowledge: live transcription, speaker identification, multilingual translation, AI summaries, action items and an AI assistant.";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  applicationName: "VoxAI",
  title: { default: title, template: "%s · VoxAI" },
  description,
  keywords: [
    "transcription",
    "meeting notes",
    "speaker diarization",
    "AI summary",
    "action items",
    "voice intelligence",
  ],
  openGraph: {
    type: "website",
    siteName: "VoxAI",
    title,
    description,
    url: siteUrl,
  },
  twitter: {
    card: "summary_large_image",
    title,
    description,
  },
  robots: { index: true, follow: true },
};

export const viewport: Viewport = {
  themeColor: "#fbfbf9",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-paper text-ink antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
