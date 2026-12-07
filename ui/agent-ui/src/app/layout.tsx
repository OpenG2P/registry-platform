import type { Metadata } from "next";
import localFont from "next/font/local";

import { AuthProvider } from "@/context/Authcontext";

import "./globals.css";

// Roboto, everywhere -- the same single face the staff portal loads, so the two
// portals read as one product rather than two.
//
// globals.css named Roboto and Roboto Slab from the start but nothing ever
// LOADED either, so every weight fell through to the local fallback: San
// Francisco for body and Georgia for headings, neither of them brand fonts.
// Branding does list Roboto Slab as a second face, but staff uses only Roboto
// and a slab serif for headings reads as a different product next to it.
//
// next/font self-hosts the font, so the running pod never needs to reach
// fonts.google.com. The files come from the @fontsource/roboto npm package, not
// next/font/google, which fetches fonts.google.com during every build: a bad
// answer from it fails the build.
const roboto = localFont({
    src: [
        { path: '../../node_modules/@fontsource/roboto/files/roboto-latin-300-normal.woff2', weight: '300', style: 'normal' },
        { path: '../../node_modules/@fontsource/roboto/files/roboto-latin-400-normal.woff2', weight: '400', style: 'normal' },
        { path: '../../node_modules/@fontsource/roboto/files/roboto-latin-500-normal.woff2', weight: '500', style: 'normal' },
        { path: '../../node_modules/@fontsource/roboto/files/roboto-latin-700-normal.woff2', weight: '700', style: 'normal' },
    ],
    display: "swap",
    variable: "--font-roboto",
});

export const metadata: Metadata = {
    title: "OpenG2P Agent Portal",
    description: "Issue printable verifiable credentials to beneficiaries.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
        <html lang="en" className={roboto.variable}>
            <body>
                <AuthProvider>{children}</AuthProvider>
            </body>
        </html>
    );
}
