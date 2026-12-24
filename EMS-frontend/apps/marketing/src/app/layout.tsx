import type { Metadata, Viewport } from "next";
import { Space_Grotesk, Inter, JetBrains_Mono, Kalam } from "next/font/google";
import "./globals.css";
import { AnalyticsConsent } from "@/components/AnalyticsConsent";
import { SIGNUP_OPEN } from "@/lib/site";

const spaceGrotesk = Space_Grotesk({
  variable: "--font-heading",
  subsets: ["latin", "latin-ext"],
  weight: ["500", "700"],
});

const inter = Inter({
  variable: "--font-body",
  subsets: ["latin", "latin-ext"],
});

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-mono",
  subsets: ["latin"],
  weight: ["400", "700"],
});

const kalam = Kalam({
  variable: "--font-accent",
  weight: ["400"],
  subsets: ["latin"],
});

const title = "Kowe: results, attendance and school fees for Nigerian schools";
const description =
  "Teachers enter marks once. Kowe works out totals and positions, builds report cards, tells parents on WhatsApp and keeps every naira of school fees on one ledger." +
  (SIGNUP_OPEN ? " Set up your school in an afternoon." : " Not live yet: join the waitlist to hear first when it opens.");

export const metadata: Metadata = {
  metadataBase: new URL("https://kowe.app"),
  title,
  description,
  applicationName: "Kowe",
  openGraph: {
    title,
    description,
    url: "https://kowe.app",
    siteName: "Kowe",
    locale: "en_NG",
    type: "website",
  },
  icons: {
    icon: [
      { url: "/favicon.ico", sizes: "48x48" },
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/favicon-32.png", sizes: "32x32", type: "image/png" },
      { url: "/favicon-16.png", sizes: "16x16", type: "image/png" },
    ],
    apple: [{ url: "/apple-touch-icon.png" }],
  },
  manifest: "/site.webmanifest",
};

export const viewport: Viewport = {
  themeColor: "#FBF6EC",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en-NG" suppressHydrationWarning>
      <head>
        {/* Lets the scroll entrances hide content only when JS is running. */}
        <script dangerouslySetInnerHTML={{ __html: "document.documentElement.classList.add('js')" }} />
      </head>
      <body
        className={`${spaceGrotesk.variable} ${inter.variable} ${jetbrainsMono.variable} ${kalam.variable} antialiased`}
      >
        {children}
        <AnalyticsConsent />
      </body>
    </html>
  );
}
