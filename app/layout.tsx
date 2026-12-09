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
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Header />
        {children}
        <Footer />
      </body>
    </html>
  );
}
