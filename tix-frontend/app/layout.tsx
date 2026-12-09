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
import { getCatalog } from "../lib/catalog";
import { CatalogProvider } from "./catalog-provider";
export default async function Layout({ children }: { children: React.ReactNode }) {
  const catalog = await getCatalog();
  return (
    <html lang="en">
      <body>
        <CatalogProvider catalog={catalog}>
        <Header />
        {children}
        <Footer />
        </CatalogProvider>
      </body>
    </html>
  );
}
