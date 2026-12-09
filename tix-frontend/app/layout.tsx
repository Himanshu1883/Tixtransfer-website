import type { Metadata } from "next";
import "./style.css";
import "./promo.css";
import "./design-tokens.css";
import "./polish.css";
import { Header, Footer } from "./navigation";
export async function generateMetadata(): Promise<Metadata> {
  const {site} = await getLayoutCatalog();
  const brand = typeof site?.brand_name === 'string' ? site.brand_name : 'TixTransfer';
  return {metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || 'https://www.tixtransfer.com'), title: {default: typeof site?.seo_title === 'string' ? site.seo_title : 'TixTransfer | Football, concerts and live events', template: `%s | ${brand}`}, description: typeof site?.seo_description === 'string' ? site.seo_description : 'Explore football fixtures, concert tours, competitions, cities and venues with TixTransfer.'};
}
export const dynamic = "force-dynamic";
import { getLayoutCatalog } from "../lib/catalog";
export default async function Layout({ children }: { children: React.ReactNode }) {
  const catalog = await getLayoutCatalog();
  return (
    <html lang="en">
      <body>
        <a className="skipLink" href="#main-content">Skip to content</a>
        <Header groups={catalog.groups} site={catalog.site} />
        {children}
        <Footer site={catalog.site} />
      </body>
    </html>
  );
}
