import type { Metadata } from "next";
import "./style.css";
import "./promo.css";
import { Header, Footer } from "./navigation";
export const metadata: Metadata = {
  title: {
    default: "TixTransfer | Football, concerts and live events",
    template: "%s | TixTransfer",
  },
  description:
    "Explore football fixtures, concert tours, competitions, cities and venues with TixTransfer.",
};
export const dynamic = "force-dynamic";
import { getLayoutCatalog } from "../lib/catalog";
export default async function Layout({ children }: { children: React.ReactNode }) {
  const catalog = await getLayoutCatalog();
  return (
    <html lang="en">
      <body>
        <Header groups={catalog.groups} />
        {children}
        <Footer />
      </body>
    </html>
  );
}
